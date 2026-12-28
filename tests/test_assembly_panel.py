"""The offline PCR / assembly panel (applications/web/static/assembly.js).

The panel is a form and a formatter: every binding site, amplicon, fragment order, junction, overhang and
risk comes from ``native.pcr`` / ``native.assembly`` over ``/api/jobs``. These tests therefore check the
wiring, the browser-side guards that mirror the engine (validation, privacy, double-submit lock, XSS
escaping), that no biology is recomputed in the browser, and that the two steps hand work to each other the
way the view claims (amplicons -> fragments, primers -> Primer QC).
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
  var S={docs:{},order:[],active:null,view:"assembly",pane:"wb",mode:"guided"};
"""

needs_node = pytest.mark.skipif(shutil.which("node") is None, reason="node not available")


def run_js(expr, seed_local=None, files=("assembly.js",), prelude=PRELUDE, data=None, tmp_path=None):
    """Run `expr` against the real panel source in node.

    A PCR result carries every binding site and the whole amplicon sequence, and an assembly result carries
    the product, so neither the script nor its input fits on a Windows command line: both go to files and the
    data arrives as ``DATA``.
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


def _pcr_result():
    from localbench.native import examples_data, pcr
    return pcr.TOOL.run({"template_circular": True, "min_anneal": 15, "max_product": 10000},
                        {"template": examples_data.pcr_template_fasta(),
                         "primers": examples_data.pcr_tailed_primers_fasta()})


def _assembly_result(method="gibson"):
    from localbench.native import assembly, examples_data
    if method == "gibson":
        return assembly.TOOL.run({"method": "gibson", "product_topology": "circular", "min_overlap": 15,
                                  "fragments_circular": False, "allow_flip": True},
                                 {"fragments": examples_data.gibson_fragments_fasta()})
    return assembly.TOOL.run({"method": "goldengate", "enzyme": "BsaI", "product_topology": "circular",
                              "fragments_circular": False, "allow_flip": True},
                             {"fragments": examples_data.goldengate_fragments_fasta()})


# --------------------------------------------------------------- module wiring & offline boundary
def test_assembly_module_is_served_in_static_and_loaded_before_app(base):
    import server
    assert "/static/assembly.js" in server.STATIC
    s, ct, body = get(base + "/static/assembly.js")
    assert s == 200 and "javascript" in ct and "function renderAssembly" in body
    _, _, index = get(base + "/")
    assert index.index("/static/inventory.js") < index.index("/static/assembly.js")
    assert index.index("/static/assembly.js") < index.index("/static/app.js")
    assert "http://" not in body and "https://" not in body


def test_panel_computes_no_biology_itself_and_cites_verified_sources():
    from localbench import evidence
    js = (STATIC / "assembly.js").read_text(encoding="utf-8")
    assert 'tool: isPcr ? "native.pcr" : "native.assembly"' in js and 'fetch("/api/jobs"' in js
    assert "/api/native/examples" in js and "/api/inventory" in js and "/api/native/enzymes" in js
    # No binding-site search, no Tm, no alignment, no digestion and no reverse complement in the browser:
    # the panel only reformats numbers the engine produced.
    assert not re.search(r"\brevcomp\b|complement\(|function asTm|tm_nn|indexOf\(primer|alignment\(", js)
    assert "searches no binding site, assembles no product and computes no Tm in the browser" in js
    for src in ("10.1126/science.2448875", "10.1038/nmeth.1318", "10.1371/journal.pone.0003647",
                "10.1371/journal.pone.0016765", "10.1021/acssynbio.8b00333", "10.1021/bi962590c"):
        assert src in js
    assert len(evidence.NATIVE_LIMITATIONS["native.pcr"]) == 6
    assert len(evidence.NATIVE_LIMITATIONS["native.assembly"]) == 6
    # The panel repeats the two honest refusals instead of implying more than the engine computes.
    assert "Bağlanma sıcaklığı (Ta) tahmin edilmez" in js
    assert "fidelity matrisleri (Potapov ve ark. 2018)" in js and "<b>yoktur</b> ve kullanılmaz" in js
    assert "Primer QC" in js


def test_the_panel_publishes_one_limit_per_engine_limitation():
    """Six engine limitations per tool, six sentences per tool in the panel: a limit that is only in the
    evidence record and not on screen is a limit the user never reads."""
    js = (STATIC / "assembly.js").read_text(encoding="utf-8")
    pcr_block = js.split("const AS_PCR_LIMITS = [", 1)[1].split("\n];", 1)[0]
    asm_block = js.split("const AS_ASM_LIMITS = [", 1)[1].split("\n];", 1)[0]
    assert pcr_block.count('\n  "') == 6 and asm_block.count('\n  "') == 6
    assert "AS_PCR_LIMITS" in js and "AS_ASM_LIMITS" in js


def test_assembly_view_is_routed_styled_and_wired_to_inventory():
    app = (STATIC / "app.js").read_text(encoding="utf-8")
    assert 'S.view === "assembly"' in app and 'typeof renderAssembly === "function"' in app
    # Reached from the bench, not from the rail: this tool acts on the document that is open, so it is
    # listed by instruments() and its button carries data-ins, not data-nav. Still one click, and the
    # route itself is unchanged.
    assert 'id: "pcr"' in app and 'nav("assembly")' in app and 'where === "assembly"' in app
    assert "assemblyCommands" in app
    css = (STATIC / "app.css").read_text(encoding="utf-8")
    for cls in (".as-steps", ".as-pcard", ".as-kpis", ".as-order", ".as-risk-bad", ".as-risk-warn",
                ".as-risk-info"):
        assert cls in css
    inv = (STATIC / "inventory.js").read_text(encoding="utf-8")
    assert 'target === "pcr" || target === "assembly"' in inv
    assert '|pcr">PCR kalıbı</button>' in inv and '|assembly">Kurgu parçası</button>' in inv


def test_js_limits_mirror_the_engine_limits():
    """A browser-side bound tighter than the engine's would block a legal run (and vice versa)."""
    from localbench.native import assembly, pcr
    js = (STATIC / "assembly.js").read_text(encoding="utf-8")
    assert f"AS_MAX_TEMPLATE = {pcr.MAX_TEMPLATE}" in js
    assert f"AS_MIN_PRIMER = {pcr.MIN_PRIMER}" in js
    assert f"AS_MAX_PRIMER = {pcr.MAX_PRIMER}" in js
    assert f"AS_MAX_PARTS = {assembly.MAX_PARTS}" in js
    assert f"AS_MIN_FRAGMENT = {assembly.MIN_FRAGMENT}" in js
    assert f"AS_MAX_FRAGMENT = {assembly.MAX_FRAGMENT}" in js
    pcr_spec = {p.name: p for p in pcr.TOOL.spec.params}
    assert re.search(rf'num\("min_anneal", {int(pcr_spec["min_anneal"].minimum)}, '
                     rf'{int(pcr_spec["min_anneal"].maximum)}', js)
    assert re.search(rf'num\("max_product", {int(pcr_spec["max_product"].minimum)}, AS_MAX_TEMPLATE', js)
    asm_spec = {p.name: p for p in assembly.TOOL.spec.params}
    assert (f"ov < {int(asm_spec['min_overlap'].minimum)} || ov > "
            f"{int(asm_spec['min_overlap'].maximum)}") in js
    # the method and topology choices are exactly the engine's
    assert set(AS_CHOICES(js, "AS_METHODS")) == {c[0] for c in asm_spec["method"].choices}
    assert set(AS_CHOICES(js, "AS_TOPOLOGY")) == {c[0] for c in asm_spec["product_topology"].choices}


def AS_CHOICES(js, name):
    block = js.split(f"const {name} = {{", 1)[1].split("}", 1)[0]
    return re.findall(r"(\w+):", block)


def test_the_enzyme_list_comes_from_the_server_and_only_type_iis():
    from localbench.native import assembly
    js = (STATIC / "assembly.js").read_text(encoding="utf-8")
    assert 'e.type === "IIS"' in js
    fallback = re.findall(r'"(\w+)"', js.split("const AS_IIS_FALLBACK = [", 1)[1].split("]", 1)[0])
    assert fallback == assembly.TYPE_IIS          # the offline fallback is the same list the engine knows


# --------------------------------------------------------------- pure helpers in node
@needs_node
def test_fasta_parsing_keeps_the_whole_header_and_the_engine_alphabet():
    data = run_js("""
      out.full = asFastaRecords(">pUC19 sentetik (2686 bp, dairesel)\\nACGTACGTAC\\n", "kalip");
      out.bare = asFastaRecords("ACGTACGTAC\\nTTTTGGGGCC\\n", "primer");
      out.empty = asFastaRecords("   ", "x");
      out.bad = asFastaRecords(">p\\nACGTZZ-ACGT\\n", "x");
      out.iupac = asFastaRecords(">p\\nACGTRYSWKMBDHVNU\\n", "x");
      out.round = asToFasta(asFastaRecords(">pUC19 sentetik (2686 bp)\\nacgt acgt\\n", "kalip"));
    """)
    o = data["out"]
    # the engine uses the whole header line as the record name; the label is only for display
    assert o["full"][0]["name"] == "pUC19 sentetik (2686 bp, dairesel)"
    assert o["full"][0]["label"] == "pUC19" and o["full"][0]["len"] == 10
    assert [r["name"] for r in o["bare"]] == ["primer1", "primer2"]
    assert o["empty"] == []
    assert o["bad"][0]["bad"] == "-Z"                      # sorted, de-duplicated
    assert o["iupac"][0]["bad"] == ""                      # the engine's ALPHABET, U included
    assert o["round"] == ">pUC19 sentetik (2686 bp)\nACGTACGT\n"


@needs_node
def test_js_validators_mirror_the_engine_refusals():
    from localbench.native import examples_data
    tpl = examples_data.pcr_template_fasta()
    fwd, rev = examples_data._pcr_footprints()
    frags = examples_data.gibson_fragments_fasta()
    data = run_js("""
      const pcrBase = {template: DATA.tpl, primers: DATA.primers, template_circular: true,
        min_anneal: 15, max_product: 20000, na_mm: 50, dnac1_nm: 25, dnac2_nm: 25};
      out.ok = asValidatePcr(pcrBase);
      out.noTemplate = asValidatePcr({...pcrBase, template: "  "});
      out.badBase = asValidatePcr({...pcrBase, template: ">t\\nACGTZZACGT"});
      out.onePrimer = asValidatePcr({...pcrBase, primers: ">a\\n" + DATA.fwd});
      out.threePrimers = asValidatePcr({...pcrBase, primers: ">a\\nACGTACGTACGTACGT\\n>b\\nACGTACGTACGTACGT\\n>c\\nACGTACGTACGTACGT"});
      out.shortPrimer = asValidatePcr({...pcrBase, primers: ">a\\nACGTACG\\n>b\\n" + DATA.rev});
      out.longPrimer = asValidatePcr({...pcrBase, primers: ">a\\n" + "A".repeat(201) + "\\n>b\\n" + DATA.rev});
      out.anneal7 = asValidatePcr({...pcrBase, min_anneal: 7});
      out.anneal61 = asValidatePcr({...pcrBase, min_anneal: 61});
      out.annealFrac = asValidatePcr({...pcrBase, min_anneal: 15.5});
      out.annealLongerThanPrimer = asValidatePcr({...pcrBase, min_anneal: 30});
      out.product49 = asValidatePcr({...pcrBase, max_product: 49});
      out.strand = asValidatePcr({...pcrBase, dnac1_nm: 10, dnac2_nm: 20});
      out.ready = asPcrReady(pcrBase);

      const asmBase = {fragments: DATA.frags, method: "gibson", product_topology: "circular",
        min_overlap: 15, enzyme: "BsaI", fragments_circular: false, allow_flip: true, na_mm: 50};
      out.asmOk = asValidateAssembly(asmBase);
      out.notFasta = asValidateAssembly({...asmBase, fragments: "ACGT".repeat(20)});
      out.oneFragment = asValidateAssembly({...asmBase, fragments: ">a\\n" + "ACGT".repeat(20)});
      out.shortFragment = asValidateAssembly({...asmBase, fragments: ">a\\nACGTACGT\\n>b\\n" + "ACGT".repeat(20)});
      out.tooMany = asValidateAssembly({...asmBase,
        fragments: Array.from({length: 13}, (_, i) => ">f" + i + "\\n" + "ACGT".repeat(20)).join("\\n")});
      out.badMethod = asValidateAssembly({...asmBase, method: "ligation"});
      out.badTopology = asValidateAssembly({...asmBase, product_topology: "round"});
      out.overlap7 = asValidateAssembly({...asmBase, min_overlap: 7});
      out.overlap201 = asValidateAssembly({...asmBase, min_overlap: 201});
      out.overlapFrac = asValidateAssembly({...asmBase, min_overlap: 15.5});
      out.noEnzyme = asValidateAssembly({...asmBase, method: "goldengate", enzyme: "  "});
      out.ggOk = asValidateAssembly({...asmBase, method: "goldengate", enzyme: "BsaI"});
      out.asmReady = asAsmReady(asmBase);
    """, data={"tpl": tpl, "primers": f">ileri\n{fwd}\n>geri\n{rev}\n", "fwd": fwd, "rev": rev,
               "frags": frags})
    o = data["out"]
    assert o["ok"]["ok"] is True and o["ready"] is True
    assert o["ok"]["params"] == {"template_circular": True, "min_anneal": 15, "max_product": 20000,
                                 "na_mm": 50, "dnac1_nm": 25, "dnac2_nm": 25}
    for key, field in [("noTemplate", "template"), ("badBase", "template"), ("onePrimer", "primers"),
                       ("threePrimers", "primers"), ("shortPrimer", "primers"), ("longPrimer", "primers"),
                       ("anneal7", "min_anneal"), ("anneal61", "min_anneal"), ("annealFrac", "min_anneal"),
                       ("annealLongerThanPrimer", "min_anneal"), ("product49", "max_product"),
                       ("strand", "dnac2_nm")]:
        assert o[key]["ok"] is False and o[key]["field"] == field, key
        assert o[key]["message"], key

    assert o["asmOk"]["ok"] is True and o["asmReady"] is True
    assert o["asmOk"]["params"] == {"method": "gibson", "product_topology": "circular",
                                    "fragments_circular": False, "allow_flip": True, "na_mm": 50,
                                    "min_overlap": 15}
    assert o["ggOk"]["params"]["enzyme"] == "BsaI" and "min_overlap" not in o["ggOk"]["params"]
    for key, field in [("notFasta", "fragments"), ("oneFragment", "fragments"),
                       ("shortFragment", "fragments"), ("tooMany", "fragments"), ("badMethod", "method"),
                       ("badTopology", "product_topology"), ("overlap7", "min_overlap"),
                       ("overlap201", "min_overlap"), ("overlapFrac", "min_overlap"),
                       ("noEnzyme", "enzyme")]:
        assert o[key]["ok"] is False and o[key]["field"] == field, key
        assert o[key]["message"], key


@needs_node
def test_the_panel_body_is_exactly_what_the_engine_accepts(base):
    """The params the browser validator produces are posted unchanged and must run: a key the engine does
    not know is rejected by /api/jobs, so this catches a drift between panel and spec."""
    from localbench.native import examples_data
    fwd, rev = examples_data._pcr_footprints()
    data = run_js("""
      out.pcr = asValidatePcr({template: DATA.tpl, primers: DATA.primers, template_circular: true,
        min_anneal: 15, max_product: 20000, na_mm: 50, dnac1_nm: 25, dnac2_nm: 25});
      out.asm = asValidateAssembly({fragments: DATA.frags, method: "goldengate",
        product_topology: "circular", min_overlap: 15, enzyme: "BsaI", fragments_circular: false,
        allow_flip: true, na_mm: 50});
    """, data={"tpl": examples_data.pcr_template_fasta(),
               "primers": f">ileri\n{fwd}\n>geri\n{rev}\n",
               "frags": examples_data.goldengate_fragments_fasta()})
    for tool, key in (("native.pcr", "pcr"), ("native.assembly", "asm")):
        v = data["out"][key]
        code, job = post_json(base, "/api/jobs", {"tool": tool, "mode": "guided",
                                                 "params": v["params"], "inputs": v["inputs"]})
        assert code == 201, (tool, job)
        for _ in range(400):
            if job["status"] not in ("queued", "running"):
                break
            import time
            time.sleep(0.15)
            _, _, body = get(base + "/api/jobs/" + job["id"])
            job = json.loads(body)
        assert job["status"] == "done", (tool, job)
        assert job["results"]["clean"] is True, tool
        # the same POST also produces the pydna-checked evidence record the panel links to
        s, _, ev = get(base + "/api/jobs/" + job["id"] + "/evidence")
        assert s == 200, tool
        assert json.loads(ev)["verification"]["status"] == "cross-checked", tool


@needs_node
def test_result_formatting_uses_only_engine_numbers():
    pcr_res, gib, gg = _pcr_result(), _assembly_result("gibson"), _assembly_result("goldengate")
    data = run_js("""
      out.pcrSummary = asPcrSummary(DATA.pcr);
      out.noSummary = asPcrSummary(null);
      out.asmSummary = asAssemblySummary(DATA.gib);
      out.ggSummary = asAssemblySummary(DATA.gg);
      out.names = asFragmentNames(DATA.gib);
      out.amplicons = asAmpliconsToFasta(DATA.pcr);
      out.siteRows = asSiteRows(DATA.pcr);
      out.card = asProductCard(DATA.pcr.products[0], DATA.pcr.intended);
      out.gibHead = asJunctionHead("gibson");
      out.ggHead = asJunctionHead("goldengate");
      out.gibRows = asJunctionRows(DATA.gib);
      out.ggRows = asJunctionRows(DATA.gg);
      out.classes = [asRiskClass("high"), asRiskClass("medium"), asRiskClass("low"), asRiskClass(null)];
      out.nums = [asNum(58.73, 1), asNum(null), asNum("x", 1), asNum(313)];
    """, data={"pcr": pcr_res, "gib": gib, "gg": gg})
    o = data["out"]
    p = pcr_res["products"][0]
    assert f"{p['length']} bp" in o["pcrSummary"]
    assert ("tek ve amaçlanan ürün" in o["pcrSummary"]) is bool(pcr_res["clean"])
    assert f"{pcr_res['n_sites']} bağlanma bölgesi" in o["pcrSummary"]
    assert o["noSummary"] == ""
    assert f"ürün {gib['product']['length']} bp dairesel" in o["asmSummary"]
    assert "risk işaretlenmedi" in o["asmSummary"] and "risk işaretlenmedi" in o["ggSummary"]
    assert o["names"] == {f["id"]: f["name"] for f in gib["fragments"]}
    assert o["amplicons"] == f">{p['id']}_{p['length']}bp\n{p['sequence']}\n"
    assert o["siteRows"].count("<tr>") == pcr_res["n_sites"]
    for site in pcr_res["sites"]:
        assert f'<td class="mono">{site["id"]}</td>' in o["siteRows"]
    assert f"{p['forward_3prime']}" in o["card"] and "amaçlanan ürün" in o["card"]
    assert "%" + f"{p['gc_percent']:.1f}".replace(".", ",") in o["card"]
    # the two methods get two different junction tables, because the engine reports different fields
    assert "Homoloji kolu" in o["gibHead"] and "Çıkıntı" in o["ggHead"]
    assert o["gibRows"].count("<tr>") == len(gib["product"]["junctions"])
    for j in gib["product"]["junctions"]:
        assert j["overlap_seq"] in o["gibRows"] and f'{j["overlap"]} bp' in o["gibRows"]
    for j in gg["product"]["junctions"]:
        assert j["overhang_seq"] in o["ggRows"] and "uyumlu" in o["ggRows"]
    # a junction names the user's fragment, with the engine id kept visible next to it
    first = gib["product"]["junctions"][0]
    assert gib["fragments"][0]["name"].split()[0] in o["gibRows"] and first["upstream"] in o["gibRows"]
    assert o["classes"] == ["bad", "warn", "info", "info"]
    assert o["nums"] == ["58,7", "—", "—", "313"]


@needs_node
def test_advisories_are_coloured_by_the_engines_risk_order():
    """``advise()`` writes one sentence per risk first, then sentences with no risk record. Colouring by
    index only works if the panel keeps that split: a 'why nothing assembled' line must not be painted with
    a risk severity it does not have."""
    data = run_js("""
      out.mixed = asAdvisoryItems({risks: [{severity: "high"}, {severity: "medium"}],
        advisories: ["bir", "iki", "uc"]});
      out.none = asAdvisoryItems({risks: [], advisories: ["sadece aciklama"]});
      out.empty = asAdvisoryItems(null);
    """)
    o = data["out"]
    assert o["mixed"].count("<li") == 3
    assert o["mixed"].index("as-risk-bad") < o["mixed"].index("as-risk-warn") < o["mixed"].index("as-risk-info")
    assert o["none"] == '<li class="as-risk-info">sadece aciklama</li>'
    assert o["empty"] == ""


@needs_node
def test_untrusted_text_is_escaped_everywhere_it_is_shown():
    data = run_js("""
      const evil = "<img src=x onerror=alert(1)>";
      out.site = asSiteRows({sites: [{id: evil, primer_name: evil, strand: "+", three_prime: 1,
        footprint: 20, tail: 0, footprint_seq: evil, wraps: false}]});
      out.card = asProductCard({id: evil, length: 10, forward_primer: evil, reverse_primer: evil,
        forward_3prime: 1, reverse_3prime: 2, forward_footprint: 1, reverse_footprint: 1,
        forward_tail: 0, reverse_tail: 0, gc_percent: 50, template_span: 10}, "P1");
      out.junction = asJunctionRows({method: "gibson", fragments: [{id: "F1", name: evil}],
        product: {junctions: [{upstream: "F1", downstream: "F1", overlap: 25, overlap_seq: evil,
          gc_percent: 50, tm_c: 60, copies_in_product: 1}]}});
      out.adv = asAdvisoryItems({risks: [{severity: "high"}], advisories: [evil]});
    """)
    for key, html in data["out"].items():
        assert "<img" not in html, key
        assert "&lt;img" in html, key


@needs_node
def test_only_method_preferences_reach_local_storage():
    """DNA never leaves the tab: the whitelist is the privacy guarantee, so it is asserted on the store
    itself, not on the code."""
    data = run_js("""
      AS.template = ">gizli\\nACGTACGTACGTACGTACGT";
      AS.primers = ">p\\nACGTACGTACGTACGTACGT";
      AS.fragments = ">f\\nACGTACGTACGTACGTACGT";
      AS.min_overlap = 32;
      AS.enzyme = "BsmBI";
      asSave();
      out.stored = JSON.parse(localStorage.getItem(AS_KEY));
      out.keys = AS_SETTING_KEYS.slice();
    """)
    stored = data["out"]["stored"]
    assert sorted(stored) == sorted(data["out"]["keys"])
    assert stored["min_overlap"] == 32 and stored["enzyme"] == "BsmBI"
    assert "ACGT" not in json.dumps(stored)
    assert not any(k in stored for k in ("template", "primers", "fragments"))
    raw = json.dumps(data["store"])
    assert "gizli" not in raw and "ACGT" not in raw


@needs_node
def test_settings_are_read_back_through_the_same_whitelist():
    seed = {"localbench-assembly-v1": json.dumps({"method": "goldengate", "enzyme": "SapI", "min_overlap": 40,
                                               "template": ">kacak\nACGTACGTACGT", "nonsense": 1})}
    data = run_js("out.as = {method: AS.method, enzyme: AS.enzyme, min_overlap: AS.min_overlap, "
                  "template: AS.template, nonsense: AS.nonsense === undefined ? null : AS.nonsense};",
                  seed_local=seed)
    o = data["out"]["as"]
    assert o["method"] == "goldengate" and o["enzyme"] == "SapI" and o["min_overlap"] == 40
    assert o["template"] == "" and o["nonsense"] is None      # a sequence or a stray key is never restored


@needs_node
def test_the_two_steps_hand_work_to_each_other():
    """The reason both tools share one view: the amplicons become the assembly's fragments, and the primers
    can be sent to Primer QC without retyping."""
    from localbench.native import examples_data
    pcr_res = _pcr_result()
    data = run_js("""
      ASX.pcrRes = DATA.pcr;
      ASX.asmRes = {product: {}};
      ASX.asmKey = "eski";
      AS.step = "pcr";
      AS.primers = DATA.primers;
      AS.fragments = ">onceki\\nACGTACGTACGTACGTACGT\\n";
      AS.fragments_circular = true;
      globalThis.pqLoadSequence = (text) => { out.sentToQc = text; };
      globalThis.nav = (where) => { out.navigated = where; };
      asSendAmpliconsToAssembly();
      out.step = AS.step;
      out.fragments = AS.fragments;
      out.circular = AS.fragments_circular;
      out.staleCleared = ASX.asmRes === null && ASX.asmKey === "";
      asSendPrimersToQc();
    """, data={"pcr": pcr_res, "primers": examples_data.pcr_tailed_primers_fasta()})
    o = data["out"]
    p = pcr_res["products"][0]
    assert o["step"] == "assembly"                        # the hand-off moves the user to the next step
    assert f">{p['id']}_{p['length']}bp" in o["fragments"] and p["sequence"] in o["fragments"]
    # appended, not replaced: an assembly needs at least two fragments and they arrive one at a time
    assert "onceki" in o["fragments"]
    assert o["circular"] is False                         # an amplicon is linear: the flag is corrected
    assert o["staleCleared"] is True                      # a result for the old fragment set is dropped
    assert o["sentToQc"].count(">") == 2                  # both primers, exactly as typed
    assert o["navigated"] == "primerqc"


@needs_node
def test_a_second_submit_is_ignored_while_a_job_runs():
    data = run_js("""
      ASX.busy = true;
      let posted = 0;
      globalThis.fetch = () => { posted++; return Promise.resolve({ok: true, json: () => ({}) }); };
      await asRun("pcr");
      out.whileBusy = posted;
      ASX.busy = false;
      AS.template = "";                       // invalid input must not post either
      AS.primers = "";
      await asRun("pcr");
      out.afterInvalid = posted;
      out.err = ASX.err && ASX.err.field;
    """)
    assert data["out"]["whileBusy"] == 0 and data["out"]["afterInvalid"] == 0
    assert data["out"]["err"] == "template"


@needs_node
def test_the_run_key_changes_with_every_parameter_the_engine_reads():
    from localbench.native import examples_data
    fwd, rev = examples_data._pcr_footprints()
    data = run_js("""
      Object.assign(AS, {template: DATA.tpl, primers: DATA.primers, template_circular: true,
        min_anneal: 15, max_product: 20000, na_mm: 50, dnac1_nm: 25, dnac2_nm: 25,
        fragments: DATA.frags, method: "gibson", product_topology: "circular", min_overlap: 15,
        enzyme: "BsaI", fragments_circular: false, allow_flip: true});
      out.pcr = asCurrentKey("pcr");
      AS.min_anneal = 18;
      out.pcrChanged = asCurrentKey("pcr");
      out.asm = asCurrentKey("assembly");
      AS.allow_flip = false;
      out.asmChanged = asCurrentKey("assembly");
      AS.fragments = "";
      out.asmInvalid = asCurrentKey("assembly");
    """, data={"tpl": examples_data.pcr_template_fasta(), "primers": f">ileri\n{fwd}\n>geri\n{rev}\n",
               "frags": examples_data.gibson_fragments_fasta()})
    o = data["out"]
    assert o["pcr"] and o["pcr"] != o["pcrChanged"]
    assert o["asm"] and o["asm"] != o["asmChanged"]
    assert o["asmInvalid"] == ""                          # an invalid state never caches as a finished run


@needs_node
def test_the_command_palette_offers_both_steps_and_says_why_one_is_off():
    data = run_js("out.cmds = assemblyCommands().map(c => ({l: c.l, off: c.off || null, "
                  "run: typeof c.run}));")
    cmds = data["out"]["cmds"]
    assert len(cmds) == 5 and all(c["run"] == "function" for c in cmds)
    text = " ".join(c["l"] for c in cmds).lower()
    for needle in ("in-silico pcr", "gibson", "golden gate"):
        assert needle in text
    # with no workbench document and no amplicon yet, the two hand-off commands explain themselves
    off = [c["off"] for c in cmds if c["off"]]
    assert off == ["tezgâhta uygun DNA yok", "üretilmiş amplikon yok"]
