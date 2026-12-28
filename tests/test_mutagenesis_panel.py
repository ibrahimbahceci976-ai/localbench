"""The offline site-directed mutagenesis panel (applications/web/static/mutagenesis.js).

The panel is a formatter: the mutant sequence, the primer pair, both melting temperatures, the protein
consequence and every verification flag come from ``native.mutagenesis`` over ``/api/jobs``. These tests
therefore check the wiring, the browser-side guards (validation, privacy, double-submit locks, XSS escaping),
and that the JS validator refuses exactly what the engine refuses - never more - so the browser cannot block a
run the engine would accept.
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
  var S={docs:{},order:[],active:null,view:"mutagenesis",pane:"wb",mode:"guided"};
"""

needs_node = pytest.mark.skipif(shutil.which("node") is None, reason="node not available")


def run_js(expr, seed_local=None, files=("mutagenesis.js",), prelude=PRELUDE):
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


def _engine_result(which="point"):
    from localbench.native import mutagenesis
    import server
    ex = server.native_examples()["native.mutagenesis"][which]
    inp, _ = mutagenesis.TOOL.prepare(ex["params"], ex["inputs"])
    return mutagenesis.TOOL.run(ex["params"], inp)


# --------------------------------------------------------------- module wiring & offline boundary
def test_mutagenesis_module_is_served_in_static_and_loaded_before_app(base):
    import server
    assert "/static/mutagenesis.js" in server.STATIC
    s, ct, body = get(base + "/static/mutagenesis.js")
    assert s == 200 and "javascript" in ct and "function renderMutagenesis" in body
    _, _, index = get(base + "/")
    assert index.index("/static/primerqc.js") < index.index("/static/mutagenesis.js")
    assert index.index("/static/mutagenesis.js") < index.index("/static/app.js")
    assert "http://" not in body and "https://" not in body


def test_panel_computes_no_biology_and_cites_verified_dois():
    from localbench import evidence
    js = (STATIC / "mutagenesis.js").read_text(encoding="utf-8")
    assert 'tool: "native.mutagenesis"' in js and 'fetch("/api/jobs"' in js
    assert "/api/native/examples" in js and "/api/inventory" in js
    # No edit applied, no primer designed, no codon translated, no thermodynamics in the browser.
    assert not re.search(r"revcomp|reverse_complement|CODON_TABLE|translate\(|Math\.log|Math\.exp|NN_TABLE|R_GAS", js)
    for doi in ("10.1186/1472-6750-8-91", "10.1093/nar/gnh110", "10.1093/nar/gnh110",
                "10.1021/bi962590c", "10.1073/pnas.95.4.1460", "10.1002/humu.22981"):
        assert doi in js
    assert len(evidence.NATIVE_LIMITATIONS["native.mutagenesis"]) == 6
    assert js.count("MG_LIMITS") >= 2 and len(re.findall(r'^\s{2}"', js, re.M)) >= 6
    # The two Tm scales are named as disagreeing, not reconciled.
    assert "81,5 + 0,41" in js and "birbirini tutmaz" in js
    # The panel points the user at the QC scan the limitations list demands.
    assert "pqLoadSequence" in js and "İkincil yapı taramasına gönder" in js


def test_mutagenesis_view_is_routed_styled_and_wired_to_inventory():
    app = (STATIC / "app.js").read_text(encoding="utf-8")
    assert 'S.view === "mutagenesis"' in app and 'typeof renderMutagenesis === "function"' in app
    # Reached from the bench, not from the rail: this tool acts on the document that is open, so it is
    # listed by instruments() and its button carries data-ins, not data-nav. Still one click, and the
    # route itself is unchanged.
    assert 'id: "mut"' in app and 'nav("mutagenesis")' in app and 'where === "mutagenesis"' in app
    assert "mutagenesisCommands" in app
    css = (STATIC / "app.css").read_text(encoding="utf-8")
    for cls in (".mg-pcard", ".mg-dia", ".mg-pkpis", ".mg-badges .badge", ".mg-eff-bad"):
        assert cls in css
    inv = (STATIC / "inventory.js").read_text(encoding="utf-8")
    assert 'target === "mutagenesis"' in inv and '|mutagenesis">Mutagenez</button>' in inv


def test_js_validator_mirrors_the_engine_parameter_windows():
    """A browser-side bound tighter than the engine's would block a legal run (and vice versa)."""
    from localbench.native import mutagenesis
    js = (STATIC / "mutagenesis.js").read_text(encoding="utf-8")
    assert f"MG_MIN_TEMPLATE = {mutagenesis.MIN_TEMPLATE}" in js
    assert f"MG_MAX_TEMPLATE = {mutagenesis.MAX_TEMPLATE}" in js
    assert f"MG_MAX_EDIT = {mutagenesis.MAX_EDIT_NT}" in js
    for key, lo, hi in (("delete_len", 1, "MG_MAX_EDIT"),
                        ("min_flank_nt", mutagenesis.MIN_FLANK_FLOOR, 40),
                        ("max_primer_len", mutagenesis.PRIMER_MIN_LEN, mutagenesis.PRIMER_MAX_LEN),
                        ("min_tm_vendor_c", 40, 120), ("na_mm", 1, 1000),
                        ("dnac1_nm", 0.01, 1000000), ("dnac2_nm", 0, 1000000)):
        assert re.search(rf'num\("{key}", {lo}, {hi},', js), key
    # the same k = dnac1 - dnac2/2 > 0 rule and the same flank-fits-in-primer rule the engine enforces
    assert "d1 - d2 / 2 <= 0" in js and "2 * flank + 1 > maxLen" in js
    # the same vocabulary, so the panel cannot offer a choice the engine rejects
    js_kinds = set(re.findall(r"^  (substitution|insertion|deletion):", js, re.M))
    assert js_kinds == set(mutagenesis.EDIT_TYPES)
    js_methods = set(re.findall(r"^  (auto|complementary|partial_overlap):", js, re.M))
    assert js_methods == set(mutagenesis.METHODS)


# --------------------------------------------------------------- pure JS helpers, privacy, XSS, busy lock
@needs_node
def test_js_validators_and_summary_on_real_engine_result():
    res = _engine_result("point")
    assert res["clean"] is True and len(res["primers"]) == 2
    data = run_js(f"""
      out.faPlain = mgFasta("acgta cgtac\\ngtacgtacgtacgtacgtacgtacgt");
      out.faKeep = mgFasta(">x plazmit\\n" + "ACGT".repeat(10));
      out.faEmpty = mgFasta("   ");
      out.tpl = mgTemplateLen(">x plazmit\\nACGT\\nacgt\\n>y\\nTTTT");
      out.tplBad = mgTemplateLen(">x\\nACGTNRGT");
      const base = {{sequence: ">t\\n" + "ACGT".repeat(25), edit_type: "substitution", position: 40,
        new_bases: "GCA", delete_len: 1, method: "auto", min_flank_nt: 12, max_primer_len: 45,
        min_tm_vendor_c: 78, cds_start: 0, na_mm: 50, dnac1_nm: 250, dnac2_nm: 250}};
      out.ok = mgValidateParams(base);
      out.empty = mgValidateParams({{...base, sequence: "   "}});
      out.badBase = mgValidateParams({{...base, sequence: ">t\\nACGTNNGTACGTACGTACGTACGTACGTACGTACGT"}});
      out.tooShort = mgValidateParams({{...base, sequence: ">t\\n" + "ACGT".repeat(6)}});
      out.noNew = mgValidateParams({{...base, new_bases: ""}});
      out.badNew = mgValidateParams({{...base, new_bases: "GCX"}});
      out.longNew = mgValidateParams({{...base, new_bases: "A".repeat(61)}});
      out.delWithNew = mgValidateParams({{...base, edit_type: "deletion", new_bases: "GCA"}});
      out.delOk = mgValidateParams({{...base, edit_type: "deletion", new_bases: "", delete_len: 3}}).ok;
      out.insZero = mgValidateParams({{...base, edit_type: "insertion", position: 0}}).ok;
      out.subZero = mgValidateParams({{...base, position: 0}});
      out.offEnd = mgValidateParams({{...base, position: 99}});
      out.insEnd = mgValidateParams({{...base, edit_type: "insertion", position: 100}}).ok;
      out.badConc = mgValidateParams({{...base, dnac1_nm: 10, dnac2_nm: 40}});
      out.okConc = mgValidateParams({{...base, dnac1_nm: 25, dnac2_nm: 40}}).ok;
      out.flankFit = mgValidateParams({{...base, min_flank_nt: 25, max_primer_len: 45}});
      out.cdsOff = mgValidateParams({{...base, cds_start: 500}});
      out.cdsOk = mgValidateParams({{...base, cds_start: 1}}).ok;
      out.junkKind = mgValidateParams({{...base, edit_type: "bogus"}});
      out.junkMethod = mgValidateParams({{...base, method: "bogus"}});
      out.ready = mgReady(base);
      out.summary = mgSummary({json.dumps(res)});
      out.noSummary = mgSummary(null);
      out.dia = mgDiagram(["5'-ACG-3'", "   |||", "3'-TGC-5'"]);
      out.diaNone = mgDiagram(null);
      out.eff = ["sessiz (silent)", "yanlış anlamlı (missense)", "anlamsız (nonsense)",
                 "çerçeve kayması", "çerçeve içi ekleme", ""].map(mgEffectClass);
      out.numFmt = [mgNum(null), mgNum(""), mgNum("x"), mgNum(-3.456, 2), mgNum(37, 0), mgNum(80.69, 2)];
    """)
    o = data["out"]
    # whitespace and line breaks are stripped, case is lifted, and a header is added
    assert o["faPlain"] == ">kalip\nACGTACGTAC" + "GTACGTACGTACGTACGTACGTACGT" + "\n"
    assert o["faKeep"] == ">x plazmit\n" + "ACGT" * 10 + "\n"
    assert o["faEmpty"] == ""
    # only the first record is measured, and lower case counts
    assert o["tpl"] == {"name": "x", "seq": "ACGTACGT", "len": 8, "bad": ""}
    assert o["tplBad"]["bad"] == "NR"
    assert o["ok"]["ok"] is True and o["ok"]["params"]["new_bases"] == "GCA"
    assert o["ok"]["params"]["edit_type"] == "substitution" and o["ok"]["template"]["len"] == 100
    assert o["empty"]["ok"] is False and o["empty"]["field"] == "sequence"
    assert o["badBase"]["ok"] is False and "A, C, G, T" in o["badBase"]["message"]
    assert o["tooShort"]["ok"] is False and "en az 30 nt" in o["tooShort"]["message"]
    assert o["noNew"]["ok"] is False and o["noNew"]["field"] == "new_bases"
    assert o["badNew"]["ok"] is False and o["badNew"]["field"] == "new_bases"
    assert o["longNew"]["ok"] is False and "en çok 60 nt" in o["longNew"]["message"]
    assert o["delWithNew"]["ok"] is False and o["delWithNew"]["field"] == "new_bases"
    assert o["delOk"] is True and o["insZero"] is True            # insertion at 0 = before the first base
    assert o["subZero"]["ok"] is False and o["subZero"]["field"] == "position"
    assert o["offEnd"]["ok"] is False and o["offEnd"]["field"] == "position"
    assert o["insEnd"] is True                                    # insertion after the last base is legal
    assert o["badConc"]["ok"] is False and o["badConc"]["field"] == "dnac2_nm"
    assert o["okConc"] is True            # engine accepts dnac2 up to 2*dnac1; the panel must not be stricter
    assert o["flankFit"]["ok"] is False and o["flankFit"]["field"] == "max_primer_len"
    assert o["cdsOff"]["ok"] is False and o["cdsOff"]["field"] == "cds_start"
    assert o["cdsOk"] is True
    assert o["junkKind"]["ok"] is False and o["junkKind"]["field"] == "edit_type"
    assert o["junkMethod"]["ok"] is False and o["junkMethod"]["field"] == "method"
    assert o["ready"] is True
    assert res["edit"]["label"] in o["summary"] and "satıcı Tm" in o["summary"] and "NN Tm" in o["summary"]
    assert "uyarı yok" in o["summary"] and "kodon 42" in o["summary"]
    assert o["noSummary"] == ""
    assert o["dia"] == "5'-ACG-3'\n   |||\n3'-TGC-5'" and o["diaNone"] == ""
    assert o["eff"] == ["ok", "warn", "bad", "bad", "warn", "ok"]
    assert o["numFmt"] == ["—", "—", "—", "-3,46", "37", "80,69"]


@needs_node
def test_js_strict_numeric_validation_rejects_silent_coercions():
    """null / whitespace / boolean must not coerce to 0 and be posted as a real design parameter."""
    data = run_js("""
      const base = {sequence: ">t\\n" + "ACGT".repeat(25), edit_type: "substitution", position: 40,
        new_bases: "GCA", delete_len: 1, method: "auto", min_flank_nt: 12, max_primer_len: 45,
        min_tm_vendor_c: 78, cds_start: 0, na_mm: 50, dnac1_nm: 250, dnac2_nm: 250};
      out.nullPos = mgValidateParams({ ...base, position: null });
      out.wsNa = mgValidateParams({ ...base, na_mm: "   " });
      out.boolCds = mgValidateParams({ ...base, cds_start: false });
      out.emptyFlank = mgValidateParams({ ...base, min_flank_nt: "" });
      out.infTm = mgValidateParams({ ...base, min_tm_vendor_c: Infinity });
      out.nanLen = mgValidateParams({ ...base, max_primer_len: "abc" });
      out.fracPos = mgValidateParams({ ...base, position: 40.5 });
      out.fracTm = mgValidateParams({ ...base, min_tm_vendor_c: 78.5 }).ok;
      out.zeroCds = mgValidateParams({ ...base, cds_start: 0 }).ok;
      out.zeroD2 = mgValidateParams({ ...base, dnac2_nm: 0 }).ok;
      out.strNum = mgValidateParams({ ...base, na_mm: "50" }).ok;
      out.lowerNew = mgValidateParams({ ...base, new_bases: " gca " }).params.new_bases;
    """)
    o = data["out"]
    assert o["nullPos"]["ok"] is False and o["nullPos"]["field"] == "position"
    assert o["wsNa"]["ok"] is False and o["wsNa"]["field"] == "na_mm"
    assert o["boolCds"]["ok"] is False and o["boolCds"]["field"] == "cds_start"
    assert o["emptyFlank"]["ok"] is False and o["emptyFlank"]["field"] == "min_flank_nt"
    assert o["infTm"]["ok"] is False and o["infTm"]["field"] == "min_tm_vendor_c"
    assert o["nanLen"]["ok"] is False and o["nanLen"]["field"] == "max_primer_len"
    assert o["fracPos"]["ok"] is False and o["fracPos"]["field"] == "position"
    assert o["fracTm"] is True and o["zeroCds"] is True and o["zeroD2"] is True and o["strNum"] is True
    assert o["lowerNew"] == "GCA"


@needs_node
def test_privacy_template_mutant_and_primers_never_written_to_localstorage():
    stale = {"localbench-mutagenesis-v1": json.dumps({"method": "partial_overlap", "min_flank_nt": 15,
                                                   "sequence": ">gizli\nACGTACGTSECRET"})}
    data = run_js("""
      out.loadedSeq = MG.sequence;
      out.loadedMethod = MG.method;
      out.loadedFlank = MG.min_flank_nt;
      MG.sequence = ">yeni\\n" + "GGGGCCCCAAAATTTT".repeat(3);
      mgSave();
      mgLoadSequence(">x\\n" + "TTTTAAAACCCCGGGG".repeat(3));
      mgSave();
      out.afterLoad = MG.sequence;
      MGX.res = { primers: [{ name: "p_mut_F", sequence: "AGCTAGCTAGCTAGCTAGCTAGCT" }] };
      mgSave();
    """, seed_local=stale)
    o = data["out"]
    assert o["loadedSeq"] == ""                 # a sequence smuggled into storage is not honoured
    assert o["loadedMethod"] == "partial_overlap" and o["loadedFlank"] == 15
    persisted = json.dumps(data["store"])
    for secret in ("SECRET", "GGGGCCCCAAAATTTT", "TTTTAAAACCCCGGGG", "AGCTAGCTAGCT"):
        assert secret not in persisted, secret
    assert "partial_overlap" in persisted
    assert o["afterLoad"] == ">x\n" + "TTTTAAAACCCCGGGG" * 3 + "\n"


@needs_node
def test_busy_and_saving_locks_prevent_double_submit_and_release_on_error():
    data = run_js("""
      let jobCalls = 0, invPosts = 0;
      fetch = async () => {
        jobCalls++;
        await new Promise(r => setTimeout(r, 10));
        return { ok: false, statusText: "Bad Request",
                 json: async () => ({ error: "position 0 zaten 'G'", field: "new_bases" }) };
      };
      api = async (url, opts) => {
        if (url === "/api/inventory" && opts && opts.method === "POST") {
          invPosts++;
          await new Promise(r => setTimeout(r, 10));
          throw new Error("disk full");
        }
        return {};
      };
      MG.sequence = ">t\\n" + "ACGT".repeat(25);
      MG.position = 40; MG.new_bases = "GCA";
      await Promise.all([mgRun(), mgRun()]);
      out.jobCalls = jobCalls;
      out.busyAfter = MGX.busy;
      out.errMsg = MGX.err && MGX.err.message;
      out.errField = MGX.err && MGX.err.field;
      out.resAfterErr = MGX.res;

      MGX.res = { clean: true, n_advisories: 0, method_used: "complementary",
        edit: { label: "c.40A>G" }, layout: { method: "complementary" },
        primers: [{ name: "t_mut_F", role: "forward", sequence: "ACGTACGTACGTACGTACGTACGT",
                    length_nt: 24, gc_percent: 50, tm_vendor_c: 80.1, tm_nn_c: 58.2,
                    flank5_nt: 10, flank3_nt: 11, mismatch_count: 1 }] };
      await Promise.all([mgSaveToInventory(), mgSaveToInventory()]);
      out.invPosts = invPosts;
      out.savingAfter = MGX.saving;
    """)
    o = data["out"]
    assert o["jobCalls"] == 1 and o["busyAfter"] is False
    assert "zaten" in o["errMsg"] and o["errField"] == "new_bases" and o["resAfterErr"] is None
    assert o["invPosts"] == 1 and o["savingAfter"] is False


@needs_node
def test_xss_escaping_and_diagram_alignment_in_rendered_panel():
    data = run_js("""
      const box = { innerHTML: "" };
      $ = sel => sel === "#mutagenesis" ? box : null;
      MGX.invList = [{ id: "i1", name: '<img src=x onerror=alert(1)>', kind: "dna", length: 400 }];
      MGX.job = "job-<script>";
      MGX.res = {
        template_name: '<svg onload=alert(1)>', template_length_nt: 297, mutant_length_nt: 297,
        mutant_name: 'mut_<b>', method_used: "complementary", clean: false, n_advisories: 1,
        edit: { type: "substitution", label: "c.124A>G <i>", position: 124, removed: "A", added: "G",
                removed_nt: 1, added_nt: 1, net_nt: 0, mismatch_count: 1, mismatch_positions: [124] },
        layout: { method: "complementary", complementary_pair: true, overlap_nt: 39 },
        primers: [{ name: '<svg onload=alert(1)>', role: "forward", sequence: "ACGTACGTACGTACGTACGTACGT",
                    length_nt: 24, gc_percent: 50, tm_vendor_c: 80.69, tm_nn_c: 58.05,
                    flank5_nt: 11, flank3_nt: 12, mismatch_count: 1, ends_gc: 1, max_run_nt: 2,
                    annealed_arms: { anchor: { sequence: "ACGTACGTACG", length_nt: 11, tm_c: 58.05 } },
                    advisories: ["<b>kotu</b> uc"] }],
        alternatives: [{ sequence: "GGGG<i>", length_nt: 40, gc_percent: 55.5, tm_vendor_c: 79.1,
                         flank5_nt: 10, flank3_nt: 12 }],
        protein: { cds_start: 1, codon_number: 42, codon_before: "AAG", codon_after: "GCA",
                   aa_before: "K", aa_after: "A", effect: "yanlış anlamlı (missense)",
                   protein_before: "PELRKCTLA", protein_after: "PELRACTLA", frameshift: false,
                   in_frame: true, net_nt: 0 },
        verification: { edit_round_trip: true, forward_unique_in_mutant: false, mutant_length_nt: 297 },
        context: { template: "ACGT", mutant: "ACGT", start: 94 },
        diagrams: { "p<i>": ["5'-ACGTAC-3'", "   ||x|||", "5'-ACGTGC-3'"] },
        conditions: { na_mm: 50, dnac1_nm: 250, dnac2_nm: 250, min_flank_nt: 12,
                      max_primer_len: 45, min_tm_vendor_c: 78 }
      };
      renderMutagenesis();
      out.html = box.innerHTML;
    """)
    html = data["out"]["html"]
    assert "<svg onload=" not in html and "<img src=x" not in html and "<script>" not in html
    assert "&lt;svg onload=alert(1)&gt;" in html and "&lt;b&gt;kotu&lt;/b&gt;" in html
    assert "job-%3Cscript%3E" in html
    # Engine diagrams are newline-joined, never comma-joined (base-to-base alignment must survive).
    assert "5&#39;-ACGTAC-3&#39;\n   ||x|||\n5&#39;-ACGTGC-3&#39;" in html
    assert ",   ||x|||" not in html
    # Both Tm scales are shown side by side, with the Turkish decimal comma.
    assert "80,69" in html and "58,05" in html
    assert "Tm (satıcı ölçeği)" in html and "Tm (yakın-komşu)" in html
    # The honest flags are surfaced, not hidden.
    assert "1 uyarı" in html and "forward_unique_in_mutant" in html
    assert "K → A" in html and "yanlış anlamlı (missense)" in html
    assert "Alternatif tasarımlar (1)" in html


@needs_node
def test_busy_guards_pulls_examples_clears_result_and_stale_banner():
    data = run_js(r"""
      let invGets = 0;
      const demo = ">demo\n" + "ACGT".repeat(80);
      doc = () => ({ name: "wb_plazmit", type: "dna", seq: "ACGT".repeat(80) });
      api = async (url, opts) => {
        if (url === "/api/native/examples") {
          return { "native.mutagenesis": {
            point: { inputs: { sequence: demo },
                     params: { edit_type: "substitution", position: 124, new_bases: "GCA",
                               method: "complementary", min_flank_nt: 12, cds_start: 1 } },
            deletion: { inputs: { sequence: demo },
                        params: { edit_type: "deletion", position: 124, delete_len: 3,
                                  method: "partial_overlap", min_flank_nt: 15, cds_start: 1 } } } };
        }
        if (url === "/api/inventory" && opts && opts.method === "POST") return { id: "new1" };
        if (url === "/api/inventory") { invGets++; return { items: [
          { id: "new1", name: "plazmit", kind: "dna", length: 4000 },
          { id: "tiny", name: "oligo", kind: "dna", length: 20 },
          { id: "pri", name: "primer1", kind: "primer", length: 24 }] }; }
        return {};
      };
      // busy blocks every external pull
      MG.sequence = ">orig\n" + "ACGT".repeat(25);
      MGX.busy = true;
      mgPullWorkbench();
      await mgPullInventory("new1");
      await mgLoadExample("point");
      out.seqWhileBusy = MG.sequence;
      MGX.busy = false;

      // loading an example clears the previous result and adopts its params
      MGX.res = { clean: true };
      MGX.job = "old-job";
      MGX.key = "old-key";
      await mgLoadExample("point");
      out.resAfterEx = MGX.res;
      out.jobAfterEx = MGX.job;
      out.keyAfterEx = MGX.key;
      out.kindAfterEx = MG.edit_type;
      out.newAfterEx = MG.new_bases;
      out.cdsAfterEx = MG.cds_start;

      // switching to the deletion example must drop the substitution bases
      await mgLoadExample("deletion");
      out.newAfterDel = MG.new_bases;
      out.dlenAfterDel = MG.delete_len;
      out.methodAfterDel = MG.method;

      // inventory list keeps only template-sized DNA records
      MGX.invList = null;
      await mgLoadInventory();
      out.invGets = invGets;
      out.invNames = (MGX.invList || []).map(x => x.name);

      // workbench pull refuses a sequence shorter than the template floor
      doc = () => ({ name: "too_short", type: "dna", seq: "ACGT" });
      MG.sequence = ">keep\n" + "ACGT".repeat(25);
      mgPullWorkbench();
      out.afterTooShort = MG.sequence;

      // stale banner: result present but parameters changed since the run
      const box = { innerHTML: "" };
      $ = sel => sel === "#mutagenesis" ? box : null;
      doc = () => null;
      MG.sequence = ">a\n" + "ACGT".repeat(25);
      MG.edit_type = "substitution"; MG.position = 40; MG.new_bases = "GCA"; MG.cds_start = 0;
      MGX.res = { template_name: "a", template_length_nt: 100, mutant_length_nt: 100, method_used: "complementary",
        clean: true, n_advisories: 0,
        edit: { label: "c.40A>G", net_nt: 0, mismatch_count: 1, mismatch_positions: [40] },
        layout: { method: "complementary" },
        primers: [{ name: "a_mut_F", role: "forward", sequence: "ACGTACGTACGTACGTACGTACGT", length_nt: 24,
                    gc_percent: 50, tm_vendor_c: 80.1, tm_nn_c: 58.2, flank5_nt: 11, flank3_nt: 12,
                    mismatch_count: 1, ends_gc: 2, max_run_nt: 1, annealed_arms: {}, advisories: [] }],
        alternatives: [], protein: null, verification: { edit_round_trip: true },
        context: { template: "A", mutant: "A", start: 1 }, diagrams: {},
        conditions: { na_mm: 50, dnac1_nm: 250, dnac2_nm: 250, min_flank_nt: 12, max_primer_len: 45,
                      min_tm_vendor_c: 78 } };
      MGX.job = "j1";
      MGX.key = mgCurrentKey();
      renderMutagenesis();
      out.freshBanner = box.innerHTML.includes("son koşudan sonra değişti");
      out.noFrameNote = box.innerHTML.includes("Okuma çerçevesi verilmedi");
      MG.min_tm_vendor_c = 84;
      renderMutagenesis();
      out.staleBanner = box.innerHTML.includes("son koşudan sonra değişti");
    """)
    o = data["out"]
    assert o["seqWhileBusy"] == ">orig\n" + "ACGT" * 25
    assert o["resAfterEx"] is None and o["jobAfterEx"] is None and o["keyAfterEx"] == ""
    assert o["kindAfterEx"] == "substitution" and o["newAfterEx"] == "GCA" and o["cdsAfterEx"] == 1
    assert o["newAfterDel"] == "" and o["dlenAfterDel"] == 3 and o["methodAfterDel"] == "partial_overlap"
    assert o["invGets"] == 1 and o["invNames"] == ["plazmit"]
    assert o["afterTooShort"] == ">keep\n" + "ACGT" * 25
    assert o["freshBanner"] is False and o["staleBanner"] is True
    assert o["noFrameNote"] is True


@needs_node
def test_primerqc_handoff_and_command_palette_entries():
    data = run_js(r"""
      out.noRes = mutagenesisCommands().map(c => c.off || null);
      let qcLoaded = null, navs = [];
      globalThis.pqLoadSequence = fa => { qcLoaded = fa; };
      nav = w => navs.push(w);
      MGX.res = { primers: [
        { name: "p_mut_F", role: "forward", sequence: "ACGTACGTACGTACGTACGTACGT" },
        { name: "p_mut_R", role: "reverse", sequence: "TGCATGCATGCATGCATGCATGCA" }] };
      mgSendToPrimerqc();
      out.qcLoaded = qcLoaded;
      out.navs = navs;
      doc = () => ({ name: "wb", type: "dna", seq: "ACGT".repeat(80) });
      out.cmds = mutagenesisCommands().map(c => [c.l, c.off || null]);
    """)
    o = data["out"]
    assert o["noRes"][1] == "tezgâhta uygun DNA yok"
    assert o["noRes"][2] == "tasarlanmış primer yok"
    assert o["qcLoaded"] == ">p_mut_F\nACGTACGTACGTACGTACGTACGT\n>p_mut_R\nTGCATGCATGCATGCATGCATGCA\n"
    assert o["navs"] == ["primerqc"]
    assert len(o["cmds"]) == 4 and all(off is None for _, off in o["cmds"])


# --------------------------------------------------------------- HTTP end-to-end
def test_http_mutagenesis_examples_jobs_files_evidence_and_error_handling(base):
    import server

    s, _, raw_ex = get(base + "/api/native/examples")
    assert s == 200
    payload = json.loads(raw_ex)["native.mutagenesis"]
    assert set(payload) == {"point", "insertion", "deletion"}

    seen = {}
    for which in ("point", "insertion", "deletion"):
        ex = payload[which]
        code, job = post_json(base, "/api/jobs",
                              {"tool": "native.mutagenesis", "inputs": ex["inputs"], "params": ex["params"]})
        assert code == 201, (which, job)
        server.JOBS.wait(job["id"])
        s, _, raw_job = get(base + f"/api/jobs/{job['id']}")
        assert s == 200
        done = json.loads(raw_job)
        assert done["status"] == "done", (which, done.get("error"))
        r = done["results"]
        assert len(r["primers"]) == 2
        assert r["verification"]["edit_round_trip"] is True
        assert r["verification"]["reverse_is_revcomp_of_window"] is True
        # the two scales are both reported and the vendor scale stays the higher one
        for p in r["primers"]:
            assert p["tm_vendor_c"] > p["tm_nn_c"]
        assert done["evidence"]["verification"]["status"] == "cross-checked"
        seen[which] = (r, job["id"])

    point, point_id = seen["point"]
    assert point["method_used"] == "complementary" and point["mutant_length_nt"] == point["template_length_nt"]
    assert point["protein"]["aa_before"] == "K" and point["protein"]["aa_after"] == "A"
    assert point["protein"]["codon_number"] == 42
    ins, _ = seen["insertion"]
    assert ins["mutant_length_nt"] == ins["template_length_nt"] + 6
    dele, _ = seen["deletion"]
    assert dele["mutant_length_nt"] == dele["template_length_nt"] - 3

    s, _, txt = get(base + f"/api/jobs/{point_id}/file/mutagenesis.txt")
    assert s == 200 and "native.mutagenesis" in txt
    s, _, mut_fa = get(base + f"/api/jobs/{point_id}/file/mutant.fasta")
    assert s == 200 and mut_fa.startswith(">")
    s, _, pri_fa = get(base + f"/api/jobs/{point_id}/file/primers.fasta")
    assert s == 200 and pri_fa.count(">") == 2
    s, _, csv_out = get(base + f"/api/jobs/{point_id}/export/csv")
    assert s == 200 and "tm_vendor_c" in csv_out
    s, _, rep_html = get(base + f"/api/jobs/{point_id}/report")
    assert s == 200 and "native.mutagenesis" in rep_html

    # Invalid inputs return HTTP 400 (never HTTP 500), with the offending field named.
    good = payload["point"]["inputs"]
    for bad_inputs, bad_params, field in (
        ({"sequence": ">a\nACGT\n"}, {"position": 2, "new_bases": "G"}, "sequence"),
        ({"sequence": ">a\n" + "ACGN" * 20 + "\n"}, {"position": 2, "new_bases": "G"}, "sequence"),
        ({"sequence": ""}, {"position": 2, "new_bases": "G"}, "sequence"),
        (good, {"edit_type": "bogus"}, "edit_type"),
        (good, {"method": "bogus"}, "method"),
        (good, {"position": 124, "new_bases": ""}, "new_bases"),
        (good, {"edit_type": "deletion", "position": 124, "delete_len": 3, "new_bases": "GCA"}, "new_bases"),
        (good, {"position": 124, "new_bases": "GCA", "min_flank_nt": 25, "max_primer_len": 45}, "max_primer_len"),
        (good, {"position": 124, "new_bases": "GCA", "dnac1_nm": 10, "dnac2_nm": 40}, "dnac2_nm"),
        (good, {"position": 100000, "new_bases": "GCA"}, "position"),
        (good, {"position": 124, "new_bases": "GCA", "cds_start": 100000}, "cds_start"),
    ):
        c, err = post_json(base, "/api/jobs",
                           {"tool": "native.mutagenesis", "inputs": bad_inputs, "params": bad_params})
        assert c == 400, (bad_inputs.get("sequence", "")[:12], bad_params, c, err)
        assert err.get("field") == field, (bad_params, err)
