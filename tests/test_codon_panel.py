"""The offline codon optimisation & CAI panel (applications/web/static/codon.js)."""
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
  var S={docs:{},order:[],active:null,view:"codon",pane:"wb",mode:"guided"};
"""

needs_node = pytest.mark.skipif(shutil.which("node") is None, reason="node not available")


def run_js(expr, seed_local=None, files=("digest.js", "codon.js"), prelude=PRELUDE):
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
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read())


# --------------------------------------------------------------- module wiring & offline boundary
def test_codon_module_is_served_in_static_and_loaded_before_app(base):
    import server
    assert "/static/codon.js" in server.STATIC
    s, ct, body = get(base + "/static/codon.js")
    assert s == 200 and "javascript" in ct and "function renderCodon" in body
    _, _, index = get(base + "/")
    assert index.index("/static/inventory.js") < index.index("/static/codon.js")
    assert index.index("/static/codon.js") < index.index("/static/app.js")
    assert "http://" not in body and "https://" not in body


def test_panel_computes_no_biology_and_cites_verified_dois():
    from localbench import evidence
    js = (STATIC / "codon.js").read_text(encoding="utf-8")
    assert 'tool: "native.codon"' in js and 'fetch("/api/jobs"' in js
    assert "/api/native/codon/hosts" in js and "/api/native/enzymes" in js and "/api/native/examples" in js
    assert not re.search(r"revcomp|complement|Math\.log|Math\.exp", js)
    assert "10.1093/nar/15.3.1281" in js
    assert "10.1093/bioinformatics/btaa558" in js
    assert len(evidence.NATIVE_LIMITATIONS["native.codon"]) == 4


def test_codon_view_is_routed_styled_and_wired_to_inventory():
    app = (STATIC / "app.js").read_text(encoding="utf-8")
    assert 'S.view === "codon"' in app and 'typeof renderCodon === "function"' in app
    # Reached from the bench, not from the rail: this tool acts on the document that is open, so it is
    # listed by instruments() and its button carries data-ins, not data-nav. Still one click, and the
    # route itself is unchanged.
    assert 'id: "codon"' in app and 'nav("codon")' in app and 'where === "codon"' in app
    assert "codonCommands" in app
    css = (STATIC / "app.css").read_text(encoding="utf-8")
    assert ".cd-kpi" in css and ".cd-srcbar" in css
    inv = (STATIC / "inventory.js").read_text(encoding="utf-8")
    assert 'target === "codon"' in inv and '|codon">Kodon</button>' in inv


# --------------------------------------------------------------- pure JS helpers, privacy, XSS, busy lock
@needs_node
def test_js_validators_and_summary_on_real_engine_result():
    from localbench.native import codon, examples_data
    inp, _ = codon.TOOL.prepare({}, {"sequence": examples_data.codon_demo_fasta()})
    res = codon.TOOL.run({}, inp)
    data = run_js(f"""
      out.faPlain = cdFasta("atg gct taa", "my_cds");
      out.faKeep = cdFasta(">x\\nATGGCTTAA");
      out.ok = cdValidateParams({{sequence: "ATGGCTTAA", host: "e_coli_316407", method: "use_best_codon",
        gc_min: 35, gc_max: 65, gc_window: 50, avoid_enzymes: "EcoRI,BsaI", max_homopolymer: 5, seed: 42}},
        ["EcoRI", "BamHI", "BsaI"]);
      out.emptyGc = cdValidateParams({{sequence: "ATGGCTTAA", host: "e_coli_316407", method: "use_best_codon",
        gc_min: "", gc_max: 65, gc_window: 50, avoid_enzymes: "", max_homopolymer: 5, seed: 42}});
      out.badRange = cdValidateParams({{sequence: "ATGGCTTAA", host: "e_coli_316407", method: "use_best_codon",
        gc_min: 60, gc_max: 62, gc_window: 50, avoid_enzymes: "", max_homopolymer: 5, seed: 42}});
      out.badEnz = cdValidateParams({{sequence: "ATGGCTTAA", host: "e_coli_316407", method: "use_best_codon",
        gc_min: 35, gc_max: 65, gc_window: 50, avoid_enzymes: "FakeEnz", max_homopolymer: 5, seed: 42}},
        ["EcoRI", "BsaI"]);
      out.summary = cdSummary({json.dumps(res)});
    """)
    o = data["out"]
    assert o["faPlain"] == ">my_cds\nATGGCTTAA\n"
    assert o["faKeep"] == ">x\nATGGCTTAA\n"
    assert o["ok"]["ok"] is True and o["ok"]["params"]["gc_min"] == 0.35 and o["ok"]["params"]["gc_max"] == 0.65
    assert o["emptyGc"]["ok"] is False and o["emptyGc"]["field"] == "gc_min"
    assert o["badRange"]["ok"] is False and o["badRange"]["field"] == "gc_min"
    assert o["badEnz"]["ok"] is False and o["badEnz"]["field"] == "avoid_enzymes"
    assert "CAI" in o["summary"] and "kodon değişti" in o["summary"]


@needs_node
def test_privacy_dna_sequence_never_written_to_localstorage():
    stale = {"localbench-codon-v1": json.dumps({"host": "h_sapiens_9606", "sequence": ">gizli\nATGGCTSECRET"})}
    data = run_js("""
      out.loadedSeq = CD.sequence;
      out.loadedHost = CD.host;
      CD.sequence = ">yeni\\nATGGCTGCTTAA";
      cdSave();
    """, seed_local=stale)
    assert data["out"]["loadedSeq"] == ""
    assert data["out"]["loadedHost"] == "h_sapiens_9606"
    persisted = json.dumps(data["store"])
    assert "SECRET" not in persisted and "ATGGCTGCTTAA" not in persisted
    assert "h_sapiens_9606" in persisted


@needs_node
def test_busy_and_saving_locks_prevent_double_submit_and_release_on_error():
    data = run_js("""
      let jobCalls = 0, invCalls = 0;
      fetch = async () => {
        jobCalls++;
        await new Promise(r => setTimeout(r, 10));
        return { ok: false, statusText: "Bad Request", json: async () => ({ error: "bad seq", field: "sequence" }) };
      };
      api = async (url) => {
        if (url === "/api/inventory") {
          invCalls++;
          await new Promise(r => setTimeout(r, 10));
          throw new Error("disk full");
        }
        return {};
      };
      CD.sequence = "ATGGCTGCTTAA";
      await Promise.all([cdRun(), cdRun()]);
      out.jobCalls = jobCalls;
      out.busyAfter = CDX.busy;
      out.errMsg = CDX.err && CDX.err.message;

      CDX.res = { name: "x", optimized_name: "x_opt", host: "e_coli_316407", host_label: "E. coli",
        method: "use_best_codon", seed: 42, optimized_sequence: "ATGGCTGCTTAA",
        before: { cai: 0.2 }, after: { cai: 0.9, gc_pct: 50 } };
      await Promise.all([cdSaveToInventory(), cdSaveToInventory()]);
      out.invCalls = invCalls;
      out.savingAfter = CDX.saving;
    """)
    o = data["out"]
    assert o["jobCalls"] == 1 and o["busyAfter"] is False and o["errMsg"] == "bad seq"
    assert o["invCalls"] == 1 and o["savingAfter"] is False


@needs_node
def test_xss_escaping_in_rendered_codon_panel():
    data = run_js("""
      const box = { innerHTML: "" };
      $ = sel => sel === "#codon" ? box : null;
      CDX.hosts = CD_FALLBACK_HOSTS;
      CDX.enzymes = { enzymes: [{ name: "EcoRI" }] };
      CDX.invList = [{ id: "i1", name: '<img src=x onerror=alert(1)>', kind: "dna", length: 30 }];
      CDX.job = "job-<script>";
      CDX.res = {
        name: "<b>bad</b>", optimized_name: '<svg onload=alert(1)>', host: "e_coli_316407",
        host_label: "E. coli <i>", method: "use_best_codon", seed: 42, length_nt: 9, n_codons: 3,
        protein_length: 2, has_terminal_stop: true, translation_verified: true, all_constraints_passed: true,
        gc_window: 0, optimized_fasta: ">x<script>\\nATGGCTTAA\\n", optimized_sequence: "ATGGCTTAA",
        before: { cai: 0.2, gc_pct: 40, forbidden_site_total: 1, rare_codon_pct: 50, max_homopolymer_run: 3 },
        after: { cai: 0.9, gc_pct: 50, forbidden_site_total: 0, rare_codon_pct: 0, max_homopolymer_run: 2 },
        diff: { cai_delta: 0.7, changed_codons: 1, changed_codons_pct: 33.3, changed_nt: 1, changed_nt_pct: 11.1, sites_removed: 1 },
        avoided_enzymes: [{ name: "EcoRI", site: "GAATTC", before_hits: 1, after_hits: 0 }],
        codon_usage: [{ aa: "A", codon: "GCT", weight: 0.5, host_freq: 0.2, before_count: 1, after_count: 0, delta: -1 }],
      };
      renderCodon();
      out.html = box.innerHTML;
    """)
    html = data["out"]["html"]
    assert "<svg onload=" not in html and "<img src=x" not in html and "<script>" not in html
    assert "&lt;svg onload=alert(1)&gt;" in html
    assert "job-%3Cscript%3E" in html


# --------------------------------------------------------------- HTTP end-to-end
def test_http_codon_hosts_example_job_evidence_and_error_handling(base):
    import server

    s, _, raw_hosts = get(base + "/api/native/codon/hosts")
    assert s == 200
    hosts_payload = json.loads(raw_hosts)
    assert len(hosts_payload["hosts"]) == 9 and hosts_payload["max_enzymes"] == 20

    s, _, raw_ex = get(base + "/api/native/examples")
    assert s == 200
    ex = json.loads(raw_ex)["native.codon"]["cds"]

    code, job = post_json(base, "/api/jobs", {"tool": "native.codon", "inputs": ex["inputs"], "params": ex["params"]})
    assert code == 201
    server.JOBS.wait(job["id"])

    s, _, raw_job = get(base + f"/api/jobs/{job['id']}")
    assert s == 200
    done = json.loads(raw_job)
    assert done["status"] == "done"
    assert done["results"]["translation_verified"] is True
    assert done["results"]["after"]["cai"] > done["results"]["before"]["cai"]
    assert done["results"]["after"]["forbidden_site_total"] == 0
    assert done["evidence"]["verification"]["status"] == "cross-checked"

    s, _, opt_fasta = get(base + f"/api/jobs/{job['id']}/file/optimized.fasta")
    assert s == 200 and opt_fasta.startswith(">ornek_cds_210nt_opt_e_coli\n")

    s, _, csv_out = get(base + f"/api/jobs/{job['id']}/export/csv")
    assert s == 200 and "weight_w" in csv_out

    s, _, rep_html = get(base + f"/api/jobs/{job['id']}/report")
    assert s == 200 and "native.codon" in rep_html

    # Invalid inputs return HTTP 400 (never HTTP 500)
    for bad_inputs, bad_params in (
        ({"sequence": "ATGGCTGCTG"}, {}),
        ({"sequence": "ATGGCTTAAATGCTG"}, {}),
        ({"sequence": "ATGGCTUUU"}, {}),
        (ex["inputs"], {"host": "invalid_host"}),
        (ex["inputs"], {"gc_min": 0.70, "gc_max": 0.50}),
    ):
        c, err = post_json(base, "/api/jobs", {"tool": "native.codon", "inputs": bad_inputs, "params": bad_params})
        assert c == 400 and "error" in err


@needs_node
def test_js_strict_numeric_validation_and_ieee754_five_percent_gc_pairs():
    """O2 regression: reject null/whitespace/boolean coercions to 0 and accept valid 0.1-step 5% GC spans."""
    data = run_js("""
      const base = { sequence: "ATGGCTGCTTAA", host: "e_coli_316407", method: "use_best_codon",
        gc_min: 35, gc_max: 65, gc_window: 50, avoid_enzymes: "", max_homopolymer: 5, seed: 42 };
      out.nullWin = cdValidateParams({ ...base, gc_window: null });
      out.wsWin = cdValidateParams({ ...base, gc_window: "   " });
      out.nullHp = cdValidateParams({ ...base, max_homopolymer: null });
      out.nullSeed = cdValidateParams({ ...base, seed: null });
      out.boolSeed = cdValidateParams({ ...base, seed: false });
      out.nullGc = cdValidateParams({ ...base, gc_min: null });
      out.zeroWin = cdValidateParams({ ...base, gc_window: 0 });
      const pairs = [[15.4, 20.4], [15.9, 20.9], [27.3, 32.3], [27.8, 32.8], [28.3, 33.3]];
      out.ieee = pairs.map(([lo, hi]) => cdValidateParams({ ...base, gc_min: lo, gc_max: hi }).ok);
      out.tooNarrow = cdValidateParams({ ...base, gc_min: 27.3, gc_max: 32.2 }).ok;
    """)
    o = data["out"]
    assert o["nullWin"]["ok"] is False and o["nullWin"]["field"] == "gc_window"
    assert o["wsWin"]["ok"] is False and o["wsWin"]["field"] == "gc_window"
    assert o["nullHp"]["ok"] is False and o["nullHp"]["field"] == "max_homopolymer"
    assert o["nullSeed"]["ok"] is False and o["nullSeed"]["field"] == "seed"
    assert o["boolSeed"]["ok"] is False and o["boolSeed"]["field"] == "seed"
    assert o["nullGc"]["ok"] is False and o["nullGc"]["field"] == "gc_min"
    assert o["zeroWin"]["ok"] is True
    assert o["ieee"] == [True, True, True, True, True]
    assert o["tooNarrow"] is False


@needs_node
def test_busy_guards_load_example_clears_stale_result_and_save_refreshes_inventory():
    """Kc2/Kc3/Kc4 regression: busy blocks external pulls, example clears old result, save refreshes invList."""
    data = run_js(r"""
      let invGets = 0;
      doc = () => ({ name: "wb_dna", type: "dna", seq: "ATGGCTGCTTAA" });
      api = async (url, opts) => {
        if (url === "/api/native/examples") {
          return { "native.codon": { cds: { inputs: { sequence: ">ex\nATGGCTGCTTAA\n" }, params: { host: "e_coli_316407" } } } };
        }
        if (url === "/api/inventory" && opts && opts.method === "POST") return { id: "new1" };
        if (url === "/api/inventory") { invGets++; return { items: [{ id: "new1", name: "opt_seq", kind: "dna", length: 12 }] }; }
        if (url === "/api/native/codon/hosts") return { available: true, hosts: CD_FALLBACK_HOSTS };
        if (url === "/api/native/enzymes") return { enzymes: [{ name: "EcoRI" }] };
        return {};
      };
      // Kc2: busy blocks cdPullWorkbench
      CD.sequence = ">orig\nATGAAATAA\n";
      CDX.busy = true;
      cdPullWorkbench();
      out.seqWhileBusy = CD.sequence;
      CDX.busy = false;

      // Kc2: cdLoadExample clears previous result/job/key
      CDX.res = { optimized_name: "old" };
      CDX.job = "old-job";
      CDX.key = "old-key";
      await cdLoadExample();
      out.resAfterEx = CDX.res;
      out.jobAfterEx = CDX.job;
      out.keyAfterEx = CDX.key;

      // Kc4: cdSaveToInventory refreshes dropdown immediately when on codon view
      CDX.hosts = CD_FALLBACK_HOSTS;
      CDX.enzymes = { enzymes: [{ name: "EcoRI" }] };
      CDX.invList = [];
      CDX.res = { name: "x", optimized_name: "x_opt_e_coli", host: "e_coli_316407", host_label: "E. coli",
        method: "use_best_codon", seed: 42, optimized_sequence: "ATGGCTGCTTAA",
        before: { cai: 0.2 }, after: { cai: 0.9, gc_pct: 50 } };
      await cdSaveToInventory();
      await new Promise(r => setTimeout(r, 15));
      out.invGets = invGets;
      out.invLen = (CDX.invList || []).length;

      // Kc3: stop_codon_changed notice rendered
      const box = { innerHTML: "" };
      $ = sel => sel === "#codon" ? box : null;
      CDX.job = "j1";
      CDX.res = {
        name: "x", optimized_name: "x_opt_e_coli", host: "e_coli_316407", host_label: "E. coli",
        method: "use_best_codon", seed: 42, length_nt: 12, n_codons: 4, protein_length: 3,
        has_terminal_stop: true, original_stop_codon: "TAG", optimized_stop_codon: "TAA", stop_codon_changed: true,
        translation_verified: true, all_constraints_passed: true, gc_window: 0,
        optimized_fasta: ">x_opt_e_coli\nATGGCTGCTTAA\n", optimized_sequence: "ATGGCTGCTTAA",
        before: { cai: 0.2, gc_pct: 40, forbidden_site_total: 0, rare_codon_pct: 0, max_homopolymer_run: 2 },
        after: { cai: 0.9, gc_pct: 50, forbidden_site_total: 0, rare_codon_pct: 0, max_homopolymer_run: 2 },
        diff: { cai_delta: 0.7, changed_codons: 1, changed_codons_pct: 25, changed_nt: 1, changed_nt_pct: 8.3, sites_removed: 0 },
        avoided_enzymes: [], codon_usage: [],
      };
      renderCodon();
      out.stopNote = box.innerHTML.includes("TAG") && box.innerHTML.includes("TAA") && box.innerHTML.includes("durdurma kodonu");
    """)
    o = data["out"]
    assert o["seqWhileBusy"] == ">orig\nATGAAATAA\n"
    assert o["resAfterEx"] is None and o["jobAfterEx"] is None and o["keyAfterEx"] == ""
    assert o["invGets"] >= 1 and o["invLen"] == 1
    assert o["stopNote"] is True


def test_http_unavailable_codon_dependencies_return_503_not_500(base, monkeypatch):
    """K1 HTTP regression: missing optional codon deps report available=false and HTTP 503 on submit."""
    from localbench.native import codon
    from localbench.native.base import ToolError

    def _missing():
        raise ToolError("unavailable", "Kodon optimizasyonu için isteğe bağlı paket(ler) kurulu değil: dnachisel.")

    monkeypatch.setattr(codon, "_load_deps", _missing)
    s, _, raw_hosts = get(base + "/api/native/codon/hosts")
    assert s == 200
    hp = json.loads(raw_hosts)
    assert hp["available"] is False and hp["hosts"] == [] and "dnachisel" in hp["unavailable_reason"]

    code, err = post_json(base, "/api/jobs", {
        "tool": "native.codon",
        "inputs": {"sequence": ">x\nATGGCTGCTTAA\n"},
        "params": {},
    })
    assert code == 503
    assert err["code"] == "unavailable" and "dnachisel" in err["error"]
