"""The offline local BLAST panel (applications/web/static/blast.js).

The view is a form and a formatter. Every hit, identity, coverage, E-value, bit score, strand, coordinate
and verification verdict comes from NCBI BLAST+ via ``native.blast`` over ``/api/jobs``; the panel parses
pasted text into FASTA records, mirrors the engine's limits so a hopeless run is refused before a job is
posted, and cuts the engine's own aligned strings into blocks.

These tests check the wiring (module served, view routed, styles and inventory hand-off present), that the
browser-side guards really are the engine's numbers, the privacy whitelist (no sequence ever reaches
``localStorage``), the double-submit lock, HTML escaping of untrusted names, and that nothing is searched,
scored or re-counted in the browser. One test posts the panel's own body to a live server and follows the
job to ``done`` with cross-checked evidence; it is skipped when no local BLAST+ is installed.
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
  function openFasta(s,k){globalThis.__opened=(globalThis.__opened||[]).concat([[s,k]])}
  function trMsg(s){return s} function doc(){return globalThis.__doc||null}
  function api(){return Promise.resolve({})}
  var S={docs:{},order:[],active:null,view:"blast",pane:"wb",mode:"guided"};
"""

needs_node = pytest.mark.skipif(shutil.which("node") is None, reason="node not available")


def _has_blast():
    from localbench.backends import blast as backend
    return backend.available("blastn") and backend.available("makeblastdb")


needs_blast = pytest.mark.skipif(not _has_blast(), reason="no local NCBI BLAST+")


def run_js(expr, seed_local=None, files=("blast.js",), prelude=PRELUDE, data=None, tmp_path=None):
    """Run `expr` against the real panel source in node.

    A BLAST result carries every aligned string, so neither the script nor its input fits on a Windows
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
        with urllib.request.urlopen(req, timeout=300) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read())


def _examples(kind="nucleotide"):
    from localbench.native import examples_data
    if kind == "protein":
        return {"query": examples_data.blast_protein_query_fasta(),
                "subject": examples_data.blast_protein_subject_fasta()}
    return {"query": examples_data.blast_query_fasta(),
            "subject": examples_data.blast_subject_fasta()}


def _blast_result(kind="nucleotide", params=None):
    from localbench.native import blast
    return blast.TOOL.run(params or ({"program": "blastp"} if kind == "protein" else {}), _examples(kind))


# --------------------------------------------------------------- module wiring & offline boundary
def test_blast_module_is_served_in_static_and_loaded_before_app(base):
    import server
    assert "/static/blast.js" in server.STATIC
    s, ct, body = get(base + "/static/blast.js")
    assert s == 200 and "javascript" in ct and "function renderBlast" in body
    _, _, index = get(base + "/")
    assert index.index("/static/inventory.js") < index.index("/static/blast.js")
    assert index.index("/static/blast.js") < index.index("/static/app.js")
    assert "http://" not in body and "https://" not in body


def test_the_panel_searches_nothing_itself_and_cites_verified_sources():
    js = (STATIC / "blast.js").read_text(encoding="utf-8")
    assert 'tool: "native.blast"' in js and 'fetch("/api/jobs"' in js
    assert "/api/native/blast/status" in js and "/api/native/examples" in js and "/api/inventory" in js
    # No seeding, no extension, no scoring matrix, no E-value and no re-verification in the browser:
    # the panel formats what the engine already produced.
    assert not re.search(r"function bl(Search|Seed|Extend|Score|Evalue[A-Z]|Verify|Recount)\b", js)
    assert not re.search(r"lambda\s*[:=]|BLOSUM62\s*[:=]\s*\{|gapPenalty|Math\.log", js, re.I)
    assert "This module searches nothing in the browser" in js
    # the one network guarantee the panel repeats: no remote mode exists to be offered
    for flag in ("-remote", "-entrez_query"):
        assert flag in js, "the panel must say which modes are refused"
    assert "blastx" in js and "tblastn" in js, "the programs that are NOT wired up are named"


@needs_node
def test_the_panel_publishes_one_limit_per_engine_limitation():
    from localbench import evidence
    from localbench.native import blast
    out = run_js("out.limits = BL_LIMITS.slice(); out.refs = BL_REFS.slice();")["out"]
    assert len(out["limits"]) == len(evidence.NATIVE_LIMITATIONS["native.blast"]) == 6
    joined = " ".join(out["limits"])
    for needle in ("sezgisel (heuristic)", "kanıtı değildir", "E-değeri", "BLAST_USAGE_REPORT=false",
                   "dağıtılmaz", "Kapsam bilerek sınırlıdır", "yeniden sayılıp"):
        assert needle in joined
    for number in (str(blast.MAX_QUERIES), str(blast.MAX_SUBJECTS),
                   f"{blast.MAX_QUERY_LENGTH:,}".replace(",", "."),
                   f"{blast.MAX_SUBJECT_LENGTH:,}".replace(",", ".")):
        assert number in joined
    assert len(out["refs"]) == len(blast.TOOL.references) == 6


def test_blast_view_is_routed_styled_and_wired_to_inventory():
    app = (STATIC / "app.js").read_text(encoding="utf-8")
    assert 'S.view === "blast" && typeof renderBlast === "function"' in app
    # Reached from the bench, not from the rail: this tool acts on the document that is open, so it is
    # listed by instruments() and its button carries data-ins, not data-nav. Still one click, and the
    # route itself is unchanged.
    assert 'id: "blast"' in app and 'nav("blast")' in app and 'where === "blast"' in app
    assert 'label: "BLAST"' in app, "the instrument keeps its name on the bench"
    assert 'else if (where === "blast")' in app
    assert 'typeof blastCommands === "function" ? blastCommands() : []' in app
    css = (STATIC / "app.css").read_text(encoding="utf-8")
    for cls in (".bl-hits", ".bl-sel", ".bl-aln", ".bl-cmd", ".bl-bad"):
        assert cls in css
    inv = (STATIC / "inventory.js").read_text(encoding="utf-8")
    assert 'target === "blast"' in inv and 'data-invopen="item|${invEsc(x.id)}|blast"' in inv
    assert "BLAST hedefine ekle" in inv


@needs_node
def test_js_limits_mirror_the_engine_limits():
    from localbench.native import blast
    data = run_js("""
      out.limits = {queries: BL_MAX_QUERIES, subjects: BL_MAX_SUBJECTS, qlen: BL_MAX_QUERY_LEN,
                    slen: BL_MAX_SUBJECT_LEN, qtotal: BL_MAX_QUERY_TOTAL, stotal: BL_MAX_SUBJECT_TOTAL,
                    short: BL_SHORT_QUERY};
      out.programs = BL_PROGRAMS.slice();
      out.tasks = BL_TASKS.slice();
      out.strands = BL_STRANDS.slice();
      out.words = BL_WORD_LIMITS;
      out.risks = Object.keys(BL_RISK_LABELS).sort();
      out.defaults = {program: BL.program, task: BL.task, evalue: BL.evalue, max_targets: BL.max_targets,
                      min_identity: BL.min_identity, min_coverage: BL.min_coverage,
                      word_size: BL.word_size, strand: BL.strand,
                      filter_low_complexity: BL.filter_low_complexity};
    """)
    o = data["out"]
    assert o["limits"] == {"queries": blast.MAX_QUERIES, "subjects": blast.MAX_SUBJECTS,
                           "qlen": blast.MAX_QUERY_LENGTH, "slen": blast.MAX_SUBJECT_LENGTH,
                           "qtotal": blast.MAX_QUERY_TOTAL, "stotal": blast.MAX_SUBJECT_TOTAL,
                           "short": blast.SHORT_QUERY}
    assert o["programs"] == list(blast.PROGRAMS) and o["tasks"] == list(blast.TASKS)
    assert o["strands"] == list(blast.STRANDS)
    assert o["words"] == {k: list(v) for k, v in blast.WORD_LIMITS.items()}
    # every risk the engine can raise has a Turkish label in the panel
    assert o["risks"] == sorted(blast.RISK_TYPES)
    # the form starts on the engine's own defaults, so an untouched run reproduces the documented behaviour
    spec = {p.name: p.default for p in blast.TOOL.spec.params}
    for key, value in o["defaults"].items():
        assert spec[key] == value, key


# --------------------------------------------------------------- parsing & validation guards
@needs_node
def test_pasted_text_becomes_fasta_the_engine_parses_the_same_way():
    from localbench.native import blast
    data = run_js("""
      out.bare = blFasta("ACGTACGTAC\\nACGTACGTAG\\n");
      out.header = blFasta(">a desc burada\\nACGT\\nACGT\\n>b ikinci\\nACGTACGA\\n");
      out.empty = blFasta("   \\n  ");
      out.crlf = blFasta(">a\\r\\nACGT\\r\\n>b\\r\\nACGA\\r\\n");
      out.counted = blCount(blFasta(">a\\nACGT--ACGT\\n>b\\nACGTACG\\n"), BL_MAX_QUERY_LEN);
      out.dup = blCount(">a\\nACGT\\n>a\\nTTTT\\n", BL_MAX_QUERY_LEN).duplicates;
      out.alphabet = [blAlphabet([{seq: "ACGTACGTNNRY"}]), blAlphabet([{seq: "MKWVTFISLLLLFSSAYS"}]),
                      blAlphabet([])];
    """)
    o = data["out"]
    assert o["empty"] == ""
    assert o["bare"] == ">dizi_1\nACGTACGTAC\n>dizi_2\nACGTACGTAG\n"
    assert "\r" not in o["crlf"]
    assert o["counted"]["n"] == 2 and o["counted"]["residues"] == 15
    assert o["counted"]["shortest"] == 7 and o["counted"]["longest"] == 8
    assert o["dup"] == ["a"]
    assert o["alphabet"] == ["nucl", "prot", "unknown"]
    # the engine reaches the same record count and the same residue count on the same text
    recs = blast.parse_fasta(">a\nACGT--ACGT\n>b\nACGTACG\n", "query", 10, 100, 1000)
    assert len(recs) == o["counted"]["n"]
    assert sum(r["length"] for r in recs) == o["counted"]["residues"]


@needs_node
def test_js_validators_mirror_the_engine_refusals():
    """Each case is refused by the engine too; the panel refuses it before spending a job."""
    nt = ">q\\n" + "ACGTTGCA" * 10 + "\\n"
    db = ">s\\n" + "ACGTTGCA" * 40 + "\\n"
    prot = ">p\\nMKWVTFISLLLLFSSAYSRGVFRR\\n"
    data = run_js(f"""
      const base = (o) => Object.assign({{}}, BL, {{query: "{nt}", subject: "{db}"}}, o || {{}});
      out.ok = blValidateParams(base()).ok;
      out.noQuery = blValidateParams(base({{query: ""}}));
      out.noSubject = blValidateParams(base({{subject: ""}}));
      out.mixed = blValidateParams(base({{subject: "{prot}"}}));
      out.wrongProgram = blValidateParams(base({{program: "blastp"}}));
      out.badProgram = blValidateParams(base({{program: "blastx"}}));
      out.badTask = blValidateParams(base({{task: "tblastn"}}));
      out.badStrand = blValidateParams(base({{strand: "ileri"}}));
      out.evalueLow = blValidateParams(base({{evalue: 0}}));
      out.evalueText = blValidateParams(base({{evalue: "çok"}}));
      out.targets0 = blValidateParams(base({{max_targets: 0}}));
      out.targetsFrac = blValidateParams(base({{max_targets: 2.5}}));
      out.identity101 = blValidateParams(base({{min_identity: 101}}));
      out.coverageNeg = blValidateParams(base({{min_coverage: -1}}));
      out.wordSmall = blValidateParams(base({{word_size: 2}}));
      out.wordBig = blValidateParams(base({{word_size: 200}}));
      out.wordLongerThanQuery = blValidateParams(base({{query: ">kisa\\nACGTACGTAC\\n", word_size: 16}}));
      out.wordOk = blValidateParams(base({{word_size: 11}})).ok;
      out.dupName = blValidateParams(base({{query: ">a\\nACGTACGTACGT\\n>a\\nACGTACGTACGA\\n"}}));
      out.emptyRecord = blValidateParams(base({{query: ">a\\n\\n>b\\nACGTACGTACGT\\n"}}));
    """)
    o = data["out"]
    assert o["ok"] is True and o["wordOk"] is True
    expected = {
        "noQuery": "query", "noSubject": "subject", "mixed": "subject", "wrongProgram": "program",
        "badProgram": "program", "badTask": "task", "badStrand": "strand", "evalueLow": "evalue",
        "evalueText": "evalue", "targets0": "max_targets", "targetsFrac": "max_targets",
        "identity101": "min_identity", "coverageNeg": "min_coverage", "wordSmall": "word_size",
        "wordBig": "word_size", "wordLongerThanQuery": "word_size", "dupName": "query",
        "emptyRecord": "query",
    }
    for key, field in expected.items():
        assert o[key]["ok"] is False, key
        assert o[key]["field"] == field, key
        assert o[key]["message"], key
    assert "tohum" in o["wordLongerThanQuery"]["message"]
    assert "aynı alfabeyi" in o["mixed"]["message"]


@needs_node
def test_an_oversized_set_is_refused_in_the_browser_before_a_job_is_posted():
    data = run_js("""
      const many = Array.from({length: BL_MAX_QUERIES + 1}, (_, i) => ">q" + i + "\\nACGTACGTACGT").join("\\n");
      out.tooMany = blValidateParams(Object.assign({}, BL, {query: many, subject: ">s\\nACGTACGTACGT"}));
      const long = ">q\\n" + "A".repeat(BL_MAX_QUERY_LEN + 1);
      out.tooLong = blValidateParams(Object.assign({}, BL, {query: long, subject: ">s\\nACGTACGTACGT"}));
      const heavy = Array.from({length: 5}, (_, i) => ">q" + i + "\\n" + "A".repeat(45000)).join("\\n");
      out.tooHeavy = blValidateParams(Object.assign({}, BL, {query: heavy, subject: ">s\\nACGTACGTACGT"}));
      let posted = 0;
      globalThis.fetch = () => { posted++; return Promise.resolve({ok: true, json: () => ({})}); };
      BL.query = many; BL.subject = ">s\\nACGTACGTACGT";
      await blRun();
      out.posted = posted;
      out.err = BLX.err && BLX.err.field;
    """)
    o = data["out"]
    assert o["tooMany"]["ok"] is False and o["tooMany"]["field"] == "query"
    assert o["tooLong"]["ok"] is False and "çok uzun" in o["tooLong"]["message"]
    assert o["tooHeavy"]["ok"] is False and "Toplam" in o["tooHeavy"]["message"]
    assert o["posted"] == 0, "an over-limit set must never reach /api/jobs"
    assert o["err"] == "query"


@needs_blast
def test_the_panel_body_is_exactly_what_the_engine_accepts(base):
    """The params the browser validator produces are posted unchanged and must run: a key the engine does
    not know is rejected by /api/jobs, so this catches a drift between panel and spec."""
    ex = _examples()
    data = run_js("""
      out.v = blValidateParams(Object.assign({}, BL, {query: DATA.query, subject: DATA.subject}));
    """, data=ex)
    v = data["out"]["v"]
    assert v["ok"] is True and v["program"] == "blastn" and v["alphabet"] == "nucl"
    code, job = post_json(base, "/api/jobs", {"tool": "native.blast", "mode": "guided",
                                             "params": v["params"],
                                             "inputs": {"query": v["query"], "subject": v["subject"]}})
    assert code == 201, job
    for _ in range(400):
        if job["status"] not in ("queued", "running"):
            break
        time.sleep(0.15)
        _, _, body = get(base + "/api/jobs/" + job["id"])
        job = json.loads(body)
    assert job["status"] == "done", job
    res = job["results"]
    assert res["n_queries"] == 4 and res["n_subjects"] == 3
    assert res["n_hits"] >= 1 and res["n_verified_hits"] == res["n_hits"]
    assert res["network"] == "none" and res["usage_report"] == "disabled"
    # the same POST also produces the Biopython-checked evidence record the panel links to
    s, _, ev = get(base + "/api/jobs/" + job["id"] + "/evidence")
    assert s == 200
    doc = json.loads(ev)
    assert doc["verification"]["status"] == "cross-checked"
    assert all(c["agree"] for c in doc["verification"]["checks"] if c["executed"])


def test_the_status_endpoint_publishes_availability_without_publishing_paths(base):
    s, _, body = get(base + "/api/native/blast/status")
    assert s == 200
    st = json.loads(body)
    from localbench.native import blast
    assert set(st) >= {"available", "version", "programs", "searched", "usage_report", "network", "hint",
                       "limits", "tasks", "programs_offered", "strands", "word_limits"}
    assert "BLAST_USAGE_REPORT=false" in st["usage_report"]
    assert st["network"].startswith("refused") and "-remote" in st["network"]
    assert st["limits"]["max_queries"] == blast.MAX_QUERIES
    assert st["limits"]["max_subject_length"] == blast.MAX_SUBJECT_LENGTH
    assert st["tasks"] == list(blast.TASKS) and st["programs_offered"] == list(blast.PROGRAMS)
    assert "REA_BLAST_PREFIX" in st["hint"]
    # names only: no absolute path of this machine is published
    assert all(re.fullmatch(r"blast[np]|makeblastdb|blastdbcmd", p) for p in st["programs"]), st["programs"]
    if st["available"]:
        assert st["version"] and st["version"][0].isdigit()


# --------------------------------------------------------------- formatting
@needs_blast
@needs_node
def test_result_formatting_uses_only_engine_numbers():
    res = _blast_result()
    data = run_js("""
      out.summary = blSummary(DATA.res);
      out.rows = blQueryRows(DATA.res);
      out.blocks = blAlignBlocks(DATA.res.hits[0], 60);
      out.wide = blAlignBlocks(DATA.res.hits[0], 10000).length;
      out.none = blAlignBlocks(null, 60);
      out.ragged = blAlignBlocks({query_aligned: "ACGT", subject_aligned: "ACG", q_start: 1, s_start: 1}, 60);
    """, data={"res": res})
    o = data["out"]
    assert f"{res['n_hits']} isabet" in o["summary"]
    assert f"doğrulanan {res['n_verified_hits']}/{res['n_hits']}" in o["summary"]
    assert res["blast_version"] in o["summary"]
    assert [r["id"] for r in o["rows"]] == [q["id"] for q in res["queries"]]
    assert [r["hits"] for r in o["rows"]] == [q["n_hits"] for q in res["queries"]]
    assert o["none"] == [] and o["ragged"] == [], "an unusable pair yields no block, not a guess"
    # the blocks are a cut of the engine's own strings: concatenating them restores them exactly
    hit = res["hits"][0]
    assert "".join(b["query"] for b in o["blocks"]) == hit["query_aligned"]
    assert "".join(b["subject"] for b in o["blocks"]) == hit["subject_aligned"]
    assert all(len(b["midline"]) == len(b["query"]) for b in o["blocks"])
    assert o["wide"] == 1
    # the midline marks identity only where both letters are present
    for b in o["blocks"]:
        for k, mark in enumerate(b["midline"]):
            same = b["query"][k] == b["subject"][k] and b["query"][k] != "-"
            assert (mark == "|") == same


@needs_node
def test_minus_strand_block_coordinates_run_backwards_like_blasts_own_report():
    data = run_js("""
      const aln = "ACGTACGTAC".repeat(4);              // 40 columns, two blocks of the minimum width 20
      out.plus = blAlignBlocks({query_aligned: aln, subject_aligned: aln,
                                q_start: 1, q_end: 40, s_start: 101, s_end: 140, strand: "plus"}, 20);
      out.minus = blAlignBlocks({query_aligned: aln, subject_aligned: aln,
                                 q_start: 1, q_end: 40, s_start: 140, s_end: 101, strand: "minus"}, 20);
      out.narrow = blAlignBlocks({query_aligned: aln, subject_aligned: aln,
                                  q_start: 1, q_end: 40, s_start: 1, s_end: 40, strand: "plus"}, 5).length;
      out.gapped = blAlignBlocks({query_aligned: "ACG--TACGT", subject_aligned: "ACGTTTACGT",
                                  q_start: 1, q_end: 8, s_start: 1, s_end: 10, strand: "plus"}, 20);
    """)
    o = data["out"]
    assert [(b["sFrom"], b["sTo"]) for b in o["plus"]] == [(101, 120), (121, 140)]
    assert [(b["sFrom"], b["sTo"]) for b in o["minus"]] == [(140, 121), (120, 101)]
    assert [(b["qFrom"], b["qTo"]) for b in o["minus"]] == [(1, 20), (21, 40)]
    assert o["narrow"] == 1, "a width below 20 falls back to the 60-column default, it is not honoured"
    # a gap consumes a column but no residue, so the query ends at 8 while the subject ends at 10
    assert o["gapped"][0]["qTo"] == 8 and o["gapped"][0]["sTo"] == 10


@needs_node
def test_numbers_are_formatted_for_turkish_without_being_recomputed():
    data = run_js("""
      out.num = [blNum(93.4567, 1), blNum(null), blNum("", 2), blNum("abc"), blNum(41)];
      out.ev = [blEvalue(1.83e-8), blEvalue(0), blEvalue(0.25), blEvalue(12345), blEvalue("x")];
      out.strict = [blStrictNum("5"), blStrictNum(""), blStrictNum(true), blStrictNum("  "),
                    blStrictNum("abc"), blStrictNum(0)];
    """)
    o = data["out"]
    assert o["num"] == ["93,5", "—", "—", "—", "41"]
    assert o["ev"][0].startswith("1,83e") and o["ev"][1] == "0"
    assert o["ev"][2] == "0,250" and "e+" in o["ev"][3] and o["ev"][4] == "—"
    assert o["strict"] == [5, None, None, None, None, 0], "booleans and blanks are not numbers"


@needs_blast
@needs_node
def test_every_risk_the_engine_raises_is_shown_with_its_own_sentence():
    res = _blast_result(params={"task": "megablast"})
    assert res["risks"], "the megablast example must raise at least one flag"
    data = run_js("""
      out.labels = DATA.res.risks.map(r => BL_RISK_LABELS[r.type] || null);
      out.messages = DATA.res.risks.map(r => r.message || null);
    """, data={"res": res})
    assert all(data["out"]["labels"]), "an unlabelled risk type would show as an empty cell"
    assert all(data["out"]["messages"]), "the engine's own Turkish sentence travels with the risk"


@needs_node
def test_untrusted_text_is_escaped_everywhere_it_is_shown():
    evil = '"><img src=x onerror="alert(1)">'
    res = {
        "program": "blastn", "task": "blastn", "db_type": "nucl", "blast_version": "2.17.0+",
        "n_queries": 1, "n_subjects": 1, "n_hits": 1, "n_verified_hits": 1, "dropped_by_filter": 0,
        "queries_without_hit": [], "clean": True, "n_risks": 0, "risks": [], "advisories": [],
        "queries": [{"id": evil, "name": evil, "length": 10, "n_hits": 1, "n_subjects": 1,
                     "best_subject": evil, "best_identity": 100.0, "best_coverage": 100.0,
                     "best_evalue": 1e-9, "best_bitscore": 20.0, "best_strand": "plus",
                     "second_subject": None, "second_identity": None, "second_evalue": None,
                     "second_bitscore": None, "bitscore_margin": None}],
        "hits": [{"id": "H1", "query": evil, "subject": evil, "identity": 100.0, "length": 10,
                  "mismatches": 0, "gap_opens": 0, "q_start": 1, "q_end": 10, "s_start": 1, "s_end": 10,
                  "evalue": 1e-9, "bitscore": 20.0, "query_length": 10, "subject_length": 10,
                  "strand": "plus", "query_aligned": "ACGTACGTAC", "subject_aligned": "ACGTACGTAC",
                  "query_coverage": 100.0, "subject_coverage": 100.0,
                  "recount": {"columns": 10, "matches": 10, "mismatches": 0, "gap_columns": 0,
                              "gap_opens": 0, "identity_percent": 100.0},
                  "verification": {"query_letters_match_input": True}, "verified": True}],
    }
    data = run_js("""
      BLX.res = DATA.res; BLX.open = "H1";
      out.hits = blHitTable(DATA.res);
      out.queries = blQueryTable(DATA.res);
      out.aln = blAlignmentView(DATA.res);
    """, data={"res": res})
    for key, html in data["out"].items():
        assert 'onerror="' not in html, key
        assert "<img" not in html, key
        assert "onerror=&quot;" in html or "&lt;img" in html, key


# --------------------------------------------------------------- privacy, locks and hand-offs
@needs_node
def test_only_search_preferences_reach_local_storage():
    """Sequences never leave the tab: the whitelist is the privacy guarantee, so it is asserted on the store
    itself, not on the code."""
    data = run_js("""
      BL.query = ">gizli\\nACGTACGTACGTACGTACGT\\n";
      BL.subject = ">gizli2\\nACGTACGTACGTACGTACGA\\n";
      BL.task = "blastn-short";
      BL.min_identity = 95;
      blSave();
      out.stored = JSON.parse(localStorage.getItem(BL_KEY));
      out.keys = BL_SETTING_KEYS.slice();
    """)
    stored = data["out"]["stored"]
    assert sorted(stored) == sorted(data["out"]["keys"])
    assert stored["task"] == "blastn-short" and stored["min_identity"] == 95
    assert "query" not in stored and "subject" not in stored
    raw = json.dumps(data["store"])
    assert "gizli" not in raw and "ACGT" not in raw


@needs_node
def test_settings_are_read_back_through_the_same_whitelist():
    seed = {"localbench-blast-v1": json.dumps({"task": "dc-megablast", "strand": "plus", "block": 100,
                                            "query": ">kacak\nACGTACGTACGT", "nonsense": 1})}
    data = run_js("out.bl = {task: BL.task, strand: BL.strand, block: BL.block, query: BL.query, "
                  "subject: BL.subject, nonsense: BL.nonsense === undefined ? null : BL.nonsense};",
                  seed_local=seed)
    o = data["out"]["bl"]
    assert o["task"] == "dc-megablast" and o["strand"] == "plus" and o["block"] == 100
    assert o["query"] == "" and o["subject"] == "" and o["nonsense"] is None


@needs_node
def test_a_second_submit_is_ignored_while_a_job_runs():
    data = run_js("""
      BLX.busy = true;
      let posted = 0;
      globalThis.fetch = () => { posted++; return Promise.resolve({ok: true, json: () => ({})}); };
      await blRun();
      out.whileBusy = posted;
      BLX.busy = false;
      BL.query = ""; BL.subject = "";       // invalid input must not post either
      await blRun();
      out.afterInvalid = posted;
      out.err = BLX.err && BLX.err.field;
    """)
    assert data["out"]["whileBusy"] == 0 and data["out"]["afterInvalid"] == 0
    assert data["out"]["err"] == "query"


@needs_node
def test_the_run_key_changes_with_every_parameter_the_engine_reads():
    data = run_js("""
      BL.query = ">q\\n" + "ACGTTGCA".repeat(10) + "\\n";
      BL.subject = ">s\\n" + "ACGTTGCA".repeat(40) + "\\n";
      out.base = blCurrentKey();
      const keys = {};
      for (const [k, v] of [["program", "blastn"], ["task", "blastn-short"], ["evalue", 1e-3],
                            ["max_targets", 10], ["min_identity", 90], ["min_coverage", 50],
                            ["word_size", 11], ["strand", "plus"], ["filter_low_complexity", false]]) {
        const old = BL[k];
        BL[k] = v;
        keys[k] = blCurrentKey();
        BL[k] = old;
      }
      out.keys = keys;
      BL.block = 80;                       // display-only: must NOT invalidate a result
      out.blockKey = blCurrentKey();
      BL.query = ">q2\\n" + "ACGTTGCA".repeat(10) + "\\n";
      out.seqKey = blCurrentKey();
    """)
    o = data["out"]
    assert o["base"]
    for key, value in o["keys"].items():
        assert value != o["base"], f"{key} does not reach the engine key"
    assert o["blockKey"] == o["base"], "the block width is a display setting, not a search parameter"
    assert o["seqKey"] != o["base"]


@needs_blast
@needs_node
def test_a_hit_region_is_handed_to_the_workbench_without_being_touched():
    res = _blast_result()
    minus = next((h for h in res["hits"] if h["strand"] == "minus"), None)
    assert minus, "the example set has a minus-strand hit"
    data = run_js("""
      BLX.res = DATA.res;
      blOpenHitSequence(DATA.id);
      out.opened = globalThis.__opened || [];
    """, data={"res": res, "id": minus["id"]})
    opened = data["out"]["opened"]
    assert len(opened) == 1
    text, kind = opened[0]
    assert kind == "blast_isabet"
    assert text.startswith(f">{minus['subject']}_{minus['s_start']}-{minus['s_end']}_ters\n")
    assert text.strip().split("\n", 1)[1] == minus["subject_aligned"].replace("-", "")


@needs_node
def test_loading_sequences_appends_and_drops_the_stale_result():
    data = run_js("""
      BLX.res = {hits: []}; BLX.job = "iş1"; BLX.key = "eski"; BLX.open = "H1";
      blLoadSequence(">a\\nACGTACGTAC\\n", "query", false);
      out.first = BL.query;
      blLoadSequence("TTTTGGGGCC\\n", "query", true);
      out.appended = BL.query;
      blLoadSequence(">s\\nACGTACGTAC\\n", "subject", false);
      out.subject = BL.subject;
      out.cleared = {res: BLX.res, job: BLX.job, key: BLX.key, open: BLX.open};
    """)
    o = data["out"]
    assert o["first"] == ">a\nACGTACGTAC\n"
    assert o["appended"] == ">a\nACGTACGTAC\n>dizi_1\nTTTTGGGGCC\n"
    assert o["subject"] == ">s\nACGTACGTAC\n"
    assert o["cleared"] == {"res": None, "job": None, "key": "", "open": None}, \
        "a result computed for other sequences must not survive a new input"


@needs_node
def test_the_workbench_hand_off_respects_the_engine_caps():
    data = run_js("""
      globalThis.__doc = {name: "devasa", seq: "A".repeat(BL_MAX_SUBJECT_LEN + 1)};
      blPullWorkbench("subject");
      out.tooLong = BL.subject;
      globalThis.__doc = {name: "bos", seq: "---"};
      blPullWorkbench("query");
      out.empty = BL.query;
      globalThis.__doc = {name: "iyi", seq: "ACGTACGTACGT"};
      blPullWorkbench("query");
      out.good = BL.query;
      out.toasts = globalThis.__toasts || [];
    """)
    o = data["out"]
    assert o["tooLong"] == "" and o["empty"] == ""
    assert o["good"] == ">iyi\nACGTACGTACGT\n"
    assert any("sınır" in t for t in o["toasts"]) and any("boş" in t for t in o["toasts"])


@needs_node
def test_the_command_palette_offers_the_view_and_says_why_an_entry_is_off():
    data = run_js("""
      globalThis.__doc = null;
      BLX.res = null;
      out.cold = blastCommands().map(c => [c.l, c.off || null]);
      globalThis.__doc = {name: "d", seq: "ACGTACGTACGT"};
      BLX.res = {hits: []};
      out.warm = blastCommands().map(c => [c.l, c.off || null]);
    """)
    cold = dict(data["out"]["cold"])
    warm = dict(data["out"]["warm"])
    assert any("Yerel BLAST araması" in label for label in cold)
    assert len(cold) == 6
    off_cold = [label for label, why in cold.items() if why]
    assert len(off_cold) == 3 and all(cold[label] for label in off_cold)
    assert not any(why for why in warm.values()), "with a document and a result nothing stays disabled"
