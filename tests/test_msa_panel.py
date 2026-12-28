"""The offline multiple sequence alignment panel (applications/web/static/msa.js).

The view is a form and a formatter: every column, guide-tree branch, identity percentage, consensus letter
and sum-of-pairs score comes from ``native.msa`` over ``/api/jobs``. These tests check the wiring, the
browser-side guards that mirror the engine (limits, validation, privacy, double-submit lock, XSS escaping),
that no alignment is recomputed in the browser, and that the hand-off to the conservation tool keeps the
engine's own rows.
"""
from __future__ import annotations

import json
import pathlib
import re
import shutil
import subprocess
import sys
import time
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
  function toast(m){globalThis.__toasts=(globalThis.__toasts||[]).concat([m])}
  function save(){} function render(){} function nav(){}
  function openFasta(){} function trMsg(s){return s} function doc(){return null}
  function api(){return Promise.resolve({})}
  var S={docs:{},order:[],active:null,view:"msa",pane:"wb",mode:"guided"};
"""

needs_node = pytest.mark.skipif(shutil.which("node") is None, reason="node not available")


def run_js(expr, seed_local=None, files=("msa.js",), prelude=PRELUDE, data=None, tmp_path=None):
    """Run `expr` against the real panel source in node.

    An alignment result carries every aligned row, so neither the script nor its input fits on a Windows
    command line: both go to files and the data arrives as ``DATA``.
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
        with urllib.request.urlopen(req, timeout=180) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read())


def _msa_result(which="protein"):
    from localbench.native import examples_data, msa
    text = examples_data.msa_protein_fasta() if which == "protein" else examples_data.msa_dna_fasta()
    params = {"seq_type": "auto"} if which == "protein" else {"seq_type": "dna", "match": 5, "mismatch": -4,
                                                              "gap_open": -10, "gap_extend": -1}
    return msa.TOOL.run(params, {"sequences": text})


# --------------------------------------------------------------- module wiring & offline boundary
def test_msa_module_is_served_in_static_and_loaded_before_app(base):
    import server
    assert "/static/msa.js" in server.STATIC
    s, ct, body = get(base + "/static/msa.js")
    assert s == 200 and "javascript" in ct and "function renderMsa" in body
    _, _, index = get(base + "/")
    assert index.index("/static/inventory.js") < index.index("/static/msa.js")
    assert index.index("/static/msa.js") < index.index("/static/app.js")
    assert "http://" not in body and "https://" not in body


def test_panel_aligns_nothing_itself_and_cites_verified_sources():
    from localbench import evidence
    js = (STATIC / "msa.js").read_text(encoding="utf-8")
    assert 'tool: "native.msa"' in js and 'fetch("/api/jobs"' in js
    assert "/api/native/examples" in js and "/api/inventory" in js
    # No dynamic programming, no substitution score, no tree building and no consensus in the browser:
    # the panel only cuts the engine's own rows into blocks.
    assert not re.search(r"function ms(Align|Upgma|Tree|Score|Consensus|Distance|Profile)\b", js)
    assert not re.search(r"BLOSUM62\s*[:=]\s*\{|gapPenalty|traceback|substitutionScore", js, re.I)
    assert "This module aligns nothing in the browser" in js
    for src in ("10.1016/0022-2836(70)90057-4", "10.1016/0022-2836(82)90398-9", "10.1007/BF02603120",
                "10.1016/0378-1119(88)90330-7", "10.1073/pnas.80.3.726", "10.1073/pnas.89.22.10915",
                "10.1093/protein/12.2.85"):
        assert src in js
    assert "Sokal" in js and "UPGMA" in js
    assert len(evidence.NATIVE_LIMITATIONS["native.msa"]) == 6
    # The panel repeats the engine's honest refusals instead of implying more than it computes.
    assert "MAFFT, MUSCLE, Clustal Omega ve T-Coffee bu pakette <b>yoktur</b>" in js
    assert "birleştirme sırasıdır, filogeni değildir" in js


@needs_node
def test_the_panel_publishes_one_limit_per_engine_limitation():
    from localbench import evidence
    from localbench.native import msa
    out = run_js("out.limits = MS_LIMITS.slice(); out.refs = MS_REFS.slice();")["out"]
    assert len(out["limits"]) == len(evidence.NATIVE_LIMITATIONS["native.msa"]) == 6
    joined = " ".join(out["limits"])
    for needle in ("progressive", "Boşluk cezası", "MAFFT", "filogeni değildir", "Kapsam bilerek sınırlıdır",
                   "çapraz kontrol"):
        assert needle in joined
    # the published caps are the engine's, spelled out for the reader
    for number in (str(msa.MAX_LENGTH), f"{msa.MAX_CELLS:,}".replace(",", "."),
                   f"{msa.MAX_TOTAL_CELLS:,}".replace(",", ".")):
        assert number in joined
    assert len(out["refs"]) == len(msa.TOOL.references) == 8


def test_msa_view_is_routed_styled_and_wired_to_inventory():
    app = (STATIC / "app.js").read_text(encoding="utf-8")
    assert 'S.view === "msa" && typeof renderMsa === "function"' in app
    # Reached from the bench, not from the rail: this tool acts on the document that is open, so it is
    # listed by instruments() and its button carries data-ins, not data-nav. Still one click, and the
    # route itself is unchanged.
    assert 'id: "msa"' in app and 'nav("msa")' in app and 'where === "msa"' in app
    # "Hizalama" alone was ambiguous: the bench also carries pairwise needle/water. The two are now named
    # apart, and neither may quietly take the other's label back.
    assert 'label: "Çoklu hizala"' in app and 'label: "İkili hizala"' in app
    assert 'else if (where === "msa")' in app
    assert 'typeof msaCommands === "function" ? msaCommands() : []' in app
    css = (STATIC / "app.css").read_text(encoding="utf-8")
    for cls in (".ms-aln", ".ms-blocks", ".ms-block", ".ms-nwk", ".ms-idtbl", ".ms-hi", ".ms-low"):
        assert cls in css
    inv = (STATIC / "inventory.js").read_text(encoding="utf-8")
    assert 'target === "msa"' in inv and 'data-invopen="item|${invEsc(x.id)}|msa"' in inv
    assert "Hizalamaya ekle" in inv


@needs_node
def test_js_limits_mirror_the_engine_limits():
    from localbench.native import msa
    data = run_js("""
      out.limits = {minSeq: MS_MIN_SEQ, maxSeq: MS_MAX_SEQ, maxLen: MS_MAX_LEN,
                    maxCells: MS_MAX_CELLS, maxTotal: MS_MAX_TOTAL_CELLS};
      out.matrices = MS_MATRICES.slice();
      out.risks = Object.keys(MS_RISK_LABELS).sort();
      out.defaults = {seq_type: MS.seq_type, matrix: MS.matrix, match: MS.match, mismatch: MS.mismatch,
                      gap_open: MS.gap_open, gap_extend: MS.gap_extend, distance: MS.distance};
    """)
    lim = data["out"]["limits"]
    assert lim["minSeq"] == msa.MIN_SEQUENCES and lim["maxSeq"] == msa.MAX_SEQUENCES
    assert lim["maxLen"] == msa.MAX_LENGTH and lim["maxCells"] == msa.MAX_CELLS
    assert lim["maxTotal"] == msa.MAX_TOTAL_CELLS
    assert data["out"]["matrices"] == msa.MATRIX_NAMES
    # every risk the engine can raise has a Turkish label in the panel
    assert data["out"]["risks"] == sorted(["twilight_zone", "gap_inflation", "mostly_gaps", "length_spread"])
    # the form starts on the engine's own defaults, so an untouched run reproduces the documented behaviour
    spec = {p.name: p.default for p in msa.TOOL.spec.params}
    for key, value in data["out"]["defaults"].items():
        assert spec[key] == value, key


@needs_node
def test_pasted_text_becomes_fasta_the_engine_parses_the_same_way():
    from localbench.native import msa
    data = run_js("""
      out.bare = msFasta("ACGTACGTAC\\nACGTACGTAG\\n");
      out.header = msFasta(">a desc burada\\nACGT\\nACGT\\n>b ikinci kayit\\nACGTACGA\\n");
      out.empty = msFasta("   \\n  ");
      out.crlf = msFasta(">a\\r\\nACGT\\r\\n>b\\r\\nACGA\\r\\n");
      out.counted = msCountSeqs(msFasta(">a\\nACGT--ACGT\\n>b\\nACGTACG\\n"));
    """)
    o = data["out"]
    assert o["empty"] == ""
    assert o["bare"] == ">dizi_1\nACGTACGTAC\n>dizi_2\nACGTACGTAG\n"
    assert "\r" not in o["crlf"]
    # the browser's records agree with the engine's, gaps removed and names kept
    recs = msa.parse_fasta(o["bare"])
    assert [r["label"] for r in recs] == ["dizi_1", "dizi_2"]
    assert [r["sequence"] for r in recs] == ["ACGTACGTAC", "ACGTACGTAG"]
    head = msa.parse_fasta(o["header"])
    assert [r["label"] for r in head] == ["a", "b"]     # label is the first word, as the engine does
    assert head[0]["sequence"] == "ACGTACGT"            # wrapped lines are joined, as the engine does
    cnt = o["counted"]
    assert cnt["n"] == 2 and [r["residues"] for r in cnt["records"]] == [8, 7]
    # the browser's cell estimate is the engine's upper bound: longest x longest per merge
    assert cnt["longest"] == 8 and cnt["mergeCells"] == 64 and cnt["cells"] == 64


@needs_node
def test_js_validators_mirror_the_engine_refusals():
    """Every refusal the browser shows must be one the engine would also make, and with the same field."""
    from localbench.native import msa
    from localbench.native.base import ToolError
    good = ">a\nMKTAYIAKQRQISFVKSH\n>b\nMKTAYIAKQRQISFVKSY\n"
    cases = [
        ("boş", {"sequences": ""}, "sequences"),
        ("tek dizi", {"sequences": ">a\nMKTAYIAKQRQ\n"}, "sequences"),
        ("yinelenen ad", {"sequences": ">a\nMKTAYIAKQRQ\n>a\nMKTAYIAKQRK\n"}, "sequences"),
        ("boş kayıt", {"sequences": ">a\nMKTAYIAKQRQ\n>b\n"}, "sequences"),
        ("çok uzun", {"sequences": f">a\n{'M' * (msa.MAX_LENGTH + 1)}\n>b\nMKTAYIAKQRQ\n"}, "sequences"),
        ("tür", {"sequences": good, "seq_type": "rna"}, "seq_type"),
        ("matris", {"sequences": good, "matrix": "PAM250"}, "matrix"),
        ("mesafe", {"sequences": good, "distance": "nj"}, "distance"),
        ("eşleşme", {"sequences": good, "match": 0}, "match"),
        ("yanlış eşleşme", {"sequences": good, "mismatch": 1}, "mismatch"),
        ("kesirli boşluk", {"sequences": good, "gap_open": -1.5}, "gap_open"),
        ("ucuz boşluk", {"sequences": ">a\nACGTACGTAC\n>b\nACGTACGTAG\n", "seq_type": "dna",
                         "match": 5, "mismatch": -4, "gap_open": -1, "gap_extend": -1}, "gap_open"),
    ]
    data = run_js("""
      out.v = DATA.cases.map(c => {
        const state = Object.assign({}, MS, c[1]);
        const r = msValidateParams(state);
        return {ok: r.ok === true, field: r.field || null, message: r.message || null,
                ready: msReady(state)};
      });
      out.good = msValidateParams(Object.assign({}, MS, {sequences: DATA.good}));
    """, data={"cases": cases, "good": good})
    for (name, patch, field), got in zip(cases, data["out"]["v"]):
        assert got["ok"] is False and got["ready"] is False, name
        assert got["field"] == field, (name, got)
        assert got["message"], name
        # the engine refuses the same input, on the same field
        params = {k: v for k, v in patch.items() if k != "sequences"}
        with pytest.raises(ToolError) as e:
            msa.TOOL.run(params, {"sequences": patch["sequences"]})
        assert e.value.field == field, (name, e.value.field)
    ok = data["out"]["good"]
    assert ok["ok"] is True and ok["n"] == 2
    assert set(ok["params"]) == {"seq_type", "matrix", "match", "mismatch", "gap_open", "gap_extend",
                                 "distance"}
    # One deliberate difference: an emptied number box is refused in the browser instead of being posted,
    # because the engine would quietly fall back to its default and the user would not see which value ran.
    blank = run_js("out.v = msValidateParams(Object.assign({}, MS, {sequences: DATA.good, gap_extend: ''}));",
                   data={"good": good})["out"]["v"]
    assert blank["ok"] is False and blank["field"] == "gap_extend"
    fallback = msa.TOOL.run({"gap_extend": ""}, {"sequences": good})
    assert fallback["conditions"]["gap_extend"] == -1


@needs_node
def test_an_oversized_set_is_refused_in_the_browser_before_a_job_is_posted():
    data = run_js("""
      const many = Array.from({length: MS_MAX_SEQ + 1}, (_, i) => ">s" + i + "\\nMKTAYIAKQRQ").join("\\n");
      out.many = msValidateParams(Object.assign({}, MS, {sequences: many}));
      const long = Array.from({length: 40}, (_, i) => ">s" + i + "\\n" + "M".repeat(MS_MAX_LEN)).join("\\n");
      out.cells = msValidateParams(Object.assign({}, MS, {sequences: long}));
    """)
    many, cells = data["out"]["many"], data["out"]["cells"]
    assert many["ok"] is False and many["field"] == "sequences" and "En fazla" in many["message"]
    assert cells["ok"] is False and "koşu sınırı" in cells["message"]


def test_the_panel_body_is_exactly_what_the_engine_accepts(base):
    """The params the browser validator produces are posted unchanged and must run: a key the engine does
    not know is rejected by /api/jobs, so this catches a drift between panel and spec."""
    from localbench.native import examples_data
    data = run_js("""
      out.v = msValidateParams(Object.assign({}, MS, {sequences: DATA.seqs, distance: "alignment"}));
    """, data={"seqs": examples_data.msa_protein_fasta()})
    v = data["out"]["v"]
    assert v["ok"] is True
    code, job = post_json(base, "/api/jobs", {"tool": "native.msa", "mode": "guided",
                                             "params": v["params"], "inputs": {"sequences": v["fasta"]}})
    assert code == 201, job
    for _ in range(400):
        if job["status"] not in ("queued", "running"):
            break
        time.sleep(0.15)
        _, _, body = get(base + "/api/jobs/" + job["id"])
        job = json.loads(body)
    assert job["status"] == "done", job
    res = job["results"]
    assert res["n_sequences"] == 5 and res["n_columns"] > 100 and res["conditions"]["distance"] == "alignment"
    # the same POST also produces the Biopython-checked evidence record the panel links to
    s, _, ev = get(base + "/api/jobs/" + job["id"] + "/evidence")
    assert s == 200
    assert json.loads(ev)["verification"]["status"] == "cross-checked"


# --------------------------------------------------------------- formatting
@needs_node
def test_result_formatting_uses_only_engine_numbers():
    res = _msa_result("protein")
    data = run_js("""
      out.summary = msSummary(DATA.res);
      out.none = msSummary(null);
      out.blocks = msBlocks(DATA.res, 60, true).map(b => ({from: b.from, to: b.to, pad: b.pad,
        marks: b.marks, rows: b.rows.map(r => ({label: r.label, text: r.text}))}));
      out.narrow = msBlocks(DATA.res, 5, false).length;     // out-of-range width falls back to 60
      out.steps = msTreeLines(DATA.res);
      out.num = [msNum(81.1534, 2), msNum(null), msNum("abc"), msNum(7)];
    """, data={"res": res})
    o = data["out"]
    assert o["none"] == ""
    assert f"{res['n_sequences']} dizi × {res['n_columns']} sütun" in o["summary"]
    assert "81,15" in o["summary"] and f"SP {res['sum_of_pairs']}" in o["summary"]
    assert f"korunmuş sütun {res['fully_conserved_columns']}" in o["summary"]
    assert o["num"] == ["81,15", "—", "—", "7"]
    # the blocks are the engine's rows, cut and nothing else: concatenating gives them back exactly
    assert len(o["blocks"]) == -(-res["n_columns"] // 60)
    for i, seq in enumerate(res["sequences"]):
        assert "".join(b["rows"][i]["text"] for b in o["blocks"]) == seq["aligned"]
    assert "".join(b["marks"] for b in o["blocks"]) == res["symbols"]
    assert o["blocks"][0]["from"] == 1 and o["blocks"][-1]["to"] == res["n_columns"]
    assert o["narrow"] == -(-res["n_columns"] // 60)
    # the merge steps are the engine's own, in order, with readable names
    assert len(o["steps"]) == len(res["merges"]) == res["n_sequences"] - 1
    labels = {s["label"] for s in res["sequences"]}
    assert o["steps"][0]["left"] in labels and o["steps"][0]["right"] in labels
    for step, merge in zip(o["steps"], res["merges"]):
        assert step["columns"] == merge["columns"] and step["distance"] == merge["distance"]
    assert o["steps"][-1]["left"].startswith("grup") or o["steps"][-1]["right"].startswith("grup")


@needs_node
def test_every_risk_the_engine_raises_is_shown_with_its_own_sentence():
    from localbench.native import examples_data, msa
    prot = examples_data.msa_protein_family()
    text = "".join(f">{n}\n{s}\n" for n, s in prot[:2]) + f">{prot[2][0]}_yarim\n{prot[2][1][:60]}\n"
    res = msa.TOOL.run({"seq_type": "auto"}, {"sequences": text})
    assert res["risks"] and res["clean"] is False
    data = run_js("""
      out.labelled = DATA.res.risks.map(r => ({label: MS_RISK_LABELS[r.type] || null,
                                               message: r.message || null}));
      out.advisories = DATA.res.advisories.length;
    """, data={"res": res})
    for row in data["out"]["labelled"]:
        assert row["label"], row                       # no untranslated risk type reaches the table
        assert row["message"]                          # and none is shown without its explanation
    assert data["out"]["advisories"] == res["n_advisories"]


@needs_node
def test_untrusted_text_is_escaped_everywhere_it_is_shown():
    res = _msa_result("dna")
    evil = '<img src=x onerror="alert(1)">'
    data = run_js("""
      const r = JSON.parse(JSON.stringify(DATA.res));
      r.sequences[0].label = DATA.evil;
      r.sequences[0].name = DATA.evil;
      r.risks = [{type: DATA.evil, severity: DATA.evil, message: DATA.evil}];
      out.blockLabel = msEsc(msBlocks(r, 60, true)[0].rows[0].label);
      out.tree = msTreeLines(r).map(s => msEsc(s.left) + "|" + msEsc(s.right)).join(" ");
      out.table = msIdentityTable(r);
      out.seqtable = msSeqTable(r);
      out.riskLabel = msEsc(MS_RISK_LABELS[r.risks[0].type] || r.risks[0].type);
    """, data={"res": res, "evil": evil})
    for key in ("blockLabel", "tree", "table", "seqtable", "riskLabel"):
        html = data["out"][key]
        assert "<img" not in html and 'onerror="' not in html, key
        if "img" in html:
            assert "&lt;img" in html and "onerror=&quot;" in html, key


# --------------------------------------------------------------- privacy, locking, hand-off
@needs_node
def test_only_alignment_preferences_reach_local_storage():
    """Sequences never leave the tab: the whitelist is the privacy guarantee, so it is asserted on the store
    itself, not on the code."""
    data = run_js("""
      MS.sequences = ">gizli\\nACGTACGTACGTACGTACGT\\n>gizli2\\nACGTACGTACGTACGTACGA";
      MS.matrix = "BLOSUM80";
      MS.block = 80;
      msSave();
      out.stored = JSON.parse(localStorage.getItem(MS_KEY));
      out.keys = MS_SETTING_KEYS.slice();
    """)
    stored = data["out"]["stored"]
    assert sorted(stored) == sorted(data["out"]["keys"])
    assert stored["matrix"] == "BLOSUM80" and stored["block"] == 80
    assert "sequences" not in stored
    raw = json.dumps(data["store"])
    assert "gizli" not in raw and "ACGT" not in raw


@needs_node
def test_settings_are_read_back_through_the_same_whitelist():
    seed = {"localbench-msa-v1": json.dumps({"matrix": "BLOSUM45", "distance": "alignment", "block": 100,
                                          "sequences": ">kacak\nACGTACGTACGT", "nonsense": 1})}
    data = run_js("out.ms = {matrix: MS.matrix, distance: MS.distance, block: MS.block, "
                  "sequences: MS.sequences, nonsense: MS.nonsense === undefined ? null : MS.nonsense};",
                  seed_local=seed)
    o = data["out"]["ms"]
    assert o["matrix"] == "BLOSUM45" and o["distance"] == "alignment" and o["block"] == 100
    assert o["sequences"] == "" and o["nonsense"] is None   # a sequence or a stray key is never restored


@needs_node
def test_a_second_submit_is_ignored_while_a_job_runs():
    data = run_js("""
      MSX.busy = true;
      let posted = 0;
      globalThis.fetch = () => { posted++; return Promise.resolve({ok: true, json: () => ({}) }); };
      await msRun();
      out.whileBusy = posted;
      MSX.busy = false;
      MS.sequences = "";                      // invalid input must not post either
      await msRun();
      out.afterInvalid = posted;
      out.err = MSX.err && MSX.err.field;
    """)
    assert data["out"]["whileBusy"] == 0 and data["out"]["afterInvalid"] == 0
    assert data["out"]["err"] == "sequences"


@needs_node
def test_the_run_key_changes_with_every_parameter_the_engine_reads():
    from localbench.native import examples_data
    data = run_js("""
      MS.sequences = DATA.seqs;
      out.base = msCurrentKey();
      const keys = {};
      for (const [k, v] of [["seq_type", "protein"], ["matrix", "BLOSUM80"], ["match", 6],
                            ["mismatch", -5], ["gap_open", -12], ["gap_extend", -2],
                            ["distance", "alignment"]]) {
        const old = MS[k];
        MS[k] = v;
        keys[k] = msCurrentKey();
        MS[k] = old;
      }
      out.keys = keys;
      MS.block = 80;                           // display-only: must NOT invalidate a finished run
      out.block = msCurrentKey();
      MS.sequences = "";
      out.invalid = msCurrentKey();
    """, data={"seqs": examples_data.msa_protein_fasta()})
    o = data["out"]
    assert o["base"]
    for key, value in o["keys"].items():
        assert value != o["base"], key
    assert o["block"] == o["base"]
    assert o["invalid"] == ""                  # an invalid state never caches as a finished run


@needs_node
def test_the_alignment_is_handed_to_the_conservation_tool_without_being_touched():
    res = _msa_result("protein")
    data = run_js("""
      MSX.res = DATA.res;
      globalThis.NT = {tool: "native.gc", inputs: {"native.conservation": {window: 20}}};
      let saved = 0;
      globalThis.ntSave = () => { saved++; };
      globalThis.nav = (where) => { out.navigated = where; };
      msSendToConservation();
      out.tool = NT.tool;
      out.alignment = NT.inputs["native.conservation"].alignment;
      out.keptWindow = NT.inputs["native.conservation"].window;
      out.saved = saved;
      out.store = JSON.stringify(localStorage.getItem("localbench-native-v1"));
      MSX.res = null;
      msSendToConservation();
      out.toasts = globalThis.__toasts || [];
    """, data={"res": res})
    o = data["out"]
    assert o["tool"] == "native.conservation" and o["navigated"] == "native"
    assert o["keptWindow"] == 20                       # the other inputs of that tool survive
    # the engine's own aligned rows, unchanged and complete
    for seq in res["sequences"]:
        assert f">{seq['name']}\n{seq['aligned']}\n" in o["alignment"]
    assert o["alignment"].count(">") == res["n_sequences"]
    assert o["saved"] == 0                             # in-memory hand-off only: no sequence is persisted
    assert o["store"] == "null"
    assert any("Önce bir hizalama" in t for t in o["toasts"])   # without a result it refuses politely


@needs_node
def test_loading_sequences_appends_and_drops_the_stale_result():
    data = run_js("""
      MS.sequences = ">a\\nACGTACGT\\n";
      MSX.res = {n_sequences: 2};
      MSX.job = "eski";
      MSX.key = "eski";
      msLoadSequence(">b\\nACGTACGA\\n", true);
      out.appended = MS.sequences;
      out.cleared = MSX.res === null && MSX.job === null && MSX.key === "";
      msLoadSequence(">c\\nACGTACGC\\n", false);
      out.replaced = MS.sequences;
      out.count = msCountSeqs(msFasta(out.appended)).n;
    """)
    o = data["out"]
    assert o["appended"].count(">") == 2 and o["count"] == 2
    assert o["cleared"] is True
    assert o["replaced"].count(">") == 1 and "ACGTACGC" in o["replaced"]


@needs_node
def test_the_command_palette_offers_the_view_and_says_why_an_entry_is_off():
    data = run_js("out.cmds = msaCommands().map(c => ({l: c.l, off: c.off || null, run: typeof c.run}));")
    cmds = data["out"]["cmds"]
    assert len(cmds) == 5 and all(c["run"] == "function" for c in cmds)
    text = " ".join(c["l"] for c in cmds).lower()
    for needle in ("hizalama", "kılavuz ağaç", "protein", "nükleotid", "korunmuşluk"):
        assert needle in text
    offs = [c["off"] for c in cmds if c["off"]]
    assert len(offs) == 2                                  # no workbench document, no result yet
    assert any("tezgâh" in o for o in offs) and any("hizalama yok" in o for o in offs)


# ------------------------------------------------- privacy: the native panel keeps inputs out of storage
NT_SECRET = ">hasta_ornegi_12345 gizli klinik dizi\nMKTAYIAKQRQISFVKSHFSRQLEERLGLIEVQ\n>b\nMKTAYIAKQRQISFVKSHFSRQLEERLGLIEVQ\n"


@needs_node
def test_the_native_panel_writes_no_input_text_to_lasting_storage():
    """Alignments and structures are somebody's data: only the tool choice and its parameters are kept."""
    res = run_js(f"""
      NT.tool = "native.conservation";
      NT.params["native.conservation"] = {{ window: 20 }};
      NT.inputs["native.conservation"] = {{ alignment: {json.dumps(NT_SECRET)} }};
      NT.names["native.conservation"] = {{ alignment: "hasta_ornegi_12345.fasta" }};
      NT.jobs = [{{ id: "job-7", tool: "native.conservation", name: "hasta_ornegi_12345.fasta" }}];
      ntSave();
      out.raw = localStorage.getItem("localbench-native-v1");
      out.memory = NT.inputs["native.conservation"].alignment;
    """, files=("nativetools.js",))
    o = res["out"]
    assert o["memory"] == NT_SECRET                       # still usable for this visit
    raw = o["raw"]
    assert raw is not None
    assert "MKTAYIAKQRQ" not in raw                        # no sequence
    assert "hasta_ornegi_12345" not in raw                 # no input name either
    assert "job-7" not in raw
    stored = json.loads(raw)
    assert set(stored) == {"tool", "params"}
    assert stored["tool"] == "native.conservation"
    assert stored["params"]["native.conservation"]["window"] == 20   # parameters do survive
    assert "MKTAYIAKQRQ" not in json.dumps(res["store"])


@needs_node
def test_input_text_left_by_an_older_build_is_removed_from_storage_on_load():
    """Older builds stored up to 1.5 M characters of input text here; loading must delete it."""
    legacy = {"tool": "native.conservation", "params": {"native.conservation": {"window": 20}},
              "inputs": {"native.conservation": {"alignment": NT_SECRET}},
              "names": {"native.conservation": {"alignment": "hasta_ornegi_12345.fasta"}},
              "jobs": [{"id": "job-7"}], "current": {"native.conservation": "job-7"}}
    res = run_js(
        'out.raw = localStorage.getItem("localbench-native-v1");'
        'out.inputs = JSON.stringify(NT.inputs); out.tool = NT.tool;',
        seed_local={"localbench-native-v1": json.dumps(legacy)}, files=("nativetools.js",),
    )
    o = res["out"]
    assert "MKTAYIAKQRQ" not in o["raw"] and "hasta_ornegi_12345" not in o["raw"]
    assert set(json.loads(o["raw"])) == {"tool", "params"}
    assert o["tool"] == "native.conservation"             # the preference survived the purge
    assert o["inputs"] == "{}"                            # and the text was not loaded into memory
    assert "MKTAYIAKQRQ" not in json.dumps(res["store"])
