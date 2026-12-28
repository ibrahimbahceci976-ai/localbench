"""The accession desk panel (applications/web/static/accession.js).

The view is a form, a formatter and — unusually for this project — a place where a public address is
printed. So these tests check three things beyond the usual wiring:

* **Nothing is fetched.** The panel's only ``fetch`` is ``/api/jobs`` and its own local endpoints. The
  provider addresses appear as text and as a plain anchor with ``rel="noopener noreferrer"``; no script
  path requests them. Asserted on the source and by counting the posts a run makes with a stubbed
  ``fetch``.
* **No accession pattern lives in the browser.** Deciding which database owns an identifier is the
  engine's job: the panel keeps exactly one loose nomination pattern (``AC_TOKEN``) for scanning an
  inventory record's free text, and asks ``/api/native/accession/formats`` for the real rules.
* **Privacy.** Only the three preferences reach ``localStorage``; the accession list and the record box
  — which carries sequence data — never do. Asserted on the store itself, not on the code.

The rest mirrors the other panel suites: the module is served and routed, the browser-side guards are the
engine's own numbers, every risk type has a Turkish label, untrusted record text is escaped, a second
submit while a job runs is ignored, and one test posts the panel's own body to a live server and follows
the job to ``done`` with cross-checked evidence.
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
FIXTURES = ROOT / "tests" / "fixtures"
sys.path.insert(0, str(ROOT / "engine"))

PRELUDE = """
  function $(){return null} function $$(){return []}
  function esc(s){return String(s==null?"":s).replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]))}
  function toast(m){globalThis.__toasts=(globalThis.__toasts||[]).concat([m])}
  function save(){} function render(){} function nav(){}
  function openFasta(s,k){globalThis.__opened=(globalThis.__opened||[]).concat([[s,k]])}
  function trMsg(s){return s} function doc(){return globalThis.__doc||null}
  function api(){return Promise.resolve({})}
  var S={docs:{},order:[],active:null,view:"accession",pane:"wb",mode:"guided"};
"""

needs_node = pytest.mark.skipif(shutil.which("node") is None, reason="node not available")


def run_js(expr, seed_local=None, files=("accession.js",), prelude=PRELUDE, data=None, tmp_path=None):
    """Run `expr` against the real panel source in node.

    A record file does not fit on a Windows command line, so both the script and its input go to files
    and the data arrives as ``DATA``.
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


def _result(accessions="NM_999999.1 XX999999.2 P04637", record="accession_genbank.gb"):
    from localbench.native import accession
    text = (FIXTURES / record).read_text(encoding="utf-8") if record else ""
    return accession.TOOL.run({"accessions": accessions}, {"record": text} if text else {})


# --------------------------------------------------------------- module wiring & offline boundary
def test_accession_module_is_served_in_static_and_loaded_before_app(base):
    import server
    assert "/static/accession.js" in server.STATIC
    s, ct, body = get(base + "/static/accession.js")
    assert s == 200 and "javascript" in ct and "function renderAccession" in body
    _, _, index = get(base + "/")
    assert index.index("/static/inventory.js") < index.index("/static/accession.js")
    assert index.index("/static/accession.js") < index.index("/static/app.js")
    # the one panel in the project that talks about public addresses must not contain one
    assert "http://" not in body and "https://" not in body


def test_the_panel_fetches_nothing_from_a_provider_and_keeps_no_accession_pattern():
    js = (STATIC / "accession.js").read_text(encoding="utf-8")
    assert 'tool: "native.accession"' in js and 'fetch("/api/jobs"' in js
    assert "/api/native/accession/formats" in js and "/api/native/examples" in js
    assert "/api/inventory" in js
    # every fetch in the panel is a local endpoint
    for target in re.findall(r"""fetch\(\s*["'`]([^"'`]+)""", js):
        assert target.startswith("/api/"), target
    for call in re.findall(r"""api\(\s*["'`]([^"'`$]*)""", js):
        assert call.startswith("/api/"), call
    # no classification in the browser: the engine owns the rules
    assert not re.search(r"function ac(Classify|Validate(Accession|Database)|Pattern|Rule)\b", js)
    assert "AC_PATTERNS" not in js and "refseq-nucleotide\"]:" not in js
    # exactly one regular expression over identifiers, and it is documented as a nomination only
    assert js.count("const AC_TOKEN") == 1
    assert "the engine still decides whether each is a real accession" in js
    assert "Nothing is downloaded, here or in the engine" in js
    # the address is offered as a link the user clicks, never as something the panel requests
    assert 'rel="noopener noreferrer"' in js
    assert "no accession is sent anywhere unless the user clicks" in js


def test_accession_view_is_routed_styled_and_wired_to_inventory():
    app = (STATIC / "app.js").read_text(encoding="utf-8")
    assert 'S.view === "accession" && typeof renderAccession === "function"' in app
    # A workspace, not a bench tool: it takes the identifiers typed on its own screen rather than acting
    # on the open document, so it is reached from the launcher.
    assert 'data-nav="accession"' in app and "Accession denetimi" in app
    assert 'else if (where === "accession")' in app
    assert 'typeof accessionCommands === "function" ? accessionCommands() : []' in app
    css = (STATIC / "app.css").read_text(encoding="utf-8")
    for cls in (".ac-plan", ".ac-url", ".ac-nonet", ".ac-bad", ".ac-sel"):
        assert cls in css
    inv = (STATIC / "inventory.js").read_text(encoding="utf-8")
    assert 'target === "accession"' in inv
    assert 'data-invopen="item|${invEsc(x.id)}|accession"' in inv
    assert "Accession denetle" in inv


@needs_node
def test_js_limits_and_choices_mirror_the_engine():
    from localbench.native import accession
    data = run_js("""
      out.limits = {accessions: AC_MAX_ACCESSIONS, length: AC_MAX_ACCESSION_LENGTH,
                    chars: AC_MAX_RECORD_CHARS, records: AC_MAX_RECORDS, seq: AC_MAX_SEQUENCE_LENGTH};
      out.databases = AC_DATABASES.slice();
      out.formats = AC_FETCH_FORMATS.slice();
      out.risks = Object.keys(AC_RISK_LABELS).sort();
      out.defaults = {database: AC.database, fetch_format: AC.fetch_format,
                      strict_version: AC.strict_version};
      out.settings = AC_SETTING_KEYS.slice();
    """)
    o = data["out"]
    assert o["limits"] == {"accessions": accession.MAX_ACCESSIONS,
                           "length": accession.MAX_ACCESSION_LENGTH,
                           "chars": accession.MAX_RECORD_CHARS,
                           "records": accession.MAX_RECORDS,
                           "seq": accession.MAX_SEQUENCE_LENGTH}
    assert o["databases"] == list(accession.DATABASES)
    assert o["formats"] == list(accession.FETCH_FORMATS)
    # every advisory the engine can raise has a Turkish label in the panel
    assert o["risks"] == sorted(accession.RISK_TYPES)
    spec = {p.name: p.default for p in accession.TOOL.spec.params}
    for key, value in o["defaults"].items():
        assert spec[key] == value, key
    # the whitelist is exactly the three preferences; accessions and record are not in it
    assert o["settings"] == ["database", "fetch_format", "strict_version"]


@needs_node
def test_the_panel_publishes_one_limit_per_engine_limitation():
    from localbench import evidence
    from localbench.native import accession
    out = run_js("out.limits = AC_LIMITS.slice(); out.refs = AC_REFS.slice();")["out"]
    assert len(out["limits"]) == len(evidence.NATIVE_LIMITATIONS["native.accession"]) == 7
    joined = " ".join(out["limits"])
    for needle in ("hiçbir şey indirmez", "Biçim geçerliliği, kaydın var olduğunu göstermez",
                   "Biçim listesi genişler", "P04637", "tekrarlanabilir değildir",
                   "verdiğiniz baytları anlatır", "Kapsam bilerek sınırlıdır"):
        assert needle in joined, needle
    # the NCBI policy, the whole reason the tool stops at text, is stated to the user
    assert "tool=" in joined and "email=" in joined
    for number in (str(accession.MAX_ACCESSIONS), str(accession.MAX_ACCESSION_LENGTH),
                   f"{accession.MAX_RECORD_CHARS:,}".replace(",", ".")):
        assert number in joined, number
    assert len(out["refs"]) == len(accession.TOOL.references) == 7


# --------------------------------------------------------------- pure helpers & validation guards
@needs_node
def test_the_accession_list_is_split_the_way_the_engine_splits_it():
    from localbench.native import accession
    text = "NM_000546.6, P04637;1TUP\n  L09137  \n"
    data = run_js(f"""
      out.split = acSplit({json.dumps(text)});
      out.empty = acSplit("   \\n ");
      out.none = acSplit(null);
      out.chars = acRecordChars("LOCUS x\\n");
    """)
    o = data["out"]
    assert o["split"] == accession.split_accessions(text)
    assert o["empty"] == [] and o["none"] == []
    assert o["chars"] == len("LOCUS x\n")


@needs_node
def test_free_text_scanning_only_nominates_and_never_decides():
    from localbench.native import accession
    data = run_js("""
      out.found = acScanText("pSYN-1 klonu, kaynak NM_000546.6 ve P04637 (bkz. 1TUP), 2026 defteri");
      out.plain = acScanText("yalnız düz bir cümle");
      out.dedup = acScanText("NM_000546.6 nm_000546.6 NM_000546.6");
      out.capped = acScanText(Array.from({length: 80}, (_, i) => "AB" + (100000 + i)).join(" ")).length;
      out.long = acScanText("A" + "1".repeat(AC_MAX_ACCESSION_LENGTH + 5));
    """)
    o = data["out"]
    assert "NM_000546.6" in o["found"] and "P04637" in o["found"]
    assert o["plain"] == []
    assert o["dedup"] == ["NM_000546.6"], "case-insensitive de-duplication, user's first spelling kept"
    assert o["capped"] == accession.MAX_ACCESSIONS, "the nomination list cannot exceed the engine's cap"
    assert o["long"] == [], "a token longer than the engine allows is not nominated"
    # a nominated token is only a candidate: '1TUP' starts with a digit and is not nominated at all,
    # while 'pSYN' has no digits — the engine is what decides, and it is asked about what *is* nominated
    for token in o["found"]:
        assert accession.classify(token)["valid"] in (True, False)


@needs_node
def test_js_validators_mirror_the_engine_refusals():
    """Each case is refused by the engine too; the panel refuses it before spending a job."""
    data = run_js("""
      const base = (o) => Object.assign({}, AC, {accessions: "NM_000546.6"}, o || {});
      out.ok = acValidateParams(base()).ok;
      out.none = acValidateParams(base({accessions: ""}));
      out.blank = acValidateParams(base({accessions: "   \\n  "}));
      out.tooLong = acValidateParams(base({accessions: "A".repeat(AC_MAX_ACCESSION_LENGTH + 1)}));
      out.tooMany = acValidateParams(base({
        accessions: Array.from({length: AC_MAX_ACCESSIONS + 1}, () => "NM_000546.6").join("\\n")}));
      out.bigRecord = acValidateParams(base({record: "x".repeat(AC_MAX_RECORD_CHARS + 1)}));
      out.badDb = acValidateParams(base({database: "nope"}));
      out.badFmt = acValidateParams(base({fetch_format: "nope"}));
      out.params = acValidateParams(base({accessions: " NM_000546.6 , P04637 "})).params;
      out.emptyRecordDropped = acValidateParams(base({record: "   "})).record;
    """)
    o = data["out"]
    assert o["ok"] is True
    expected = {"none": "accessions", "blank": "accessions", "tooLong": "accessions",
                "tooMany": "accessions", "bigRecord": "record", "badDb": "database",
                "badFmt": "fetch_format"}
    for key, field in expected.items():
        assert o[key]["ok"] is False, key
        assert o[key]["field"] == field, key
        assert o[key]["message"], key
    # the posted params are normalised the same way the engine normalises them
    assert o["params"]["accessions"] == "NM_000546.6\nP04637"
    assert o["params"]["database"] == "auto" and o["params"]["strict_version"] is True
    assert o["emptyRecordDropped"] == "", "a whitespace-only record is not posted as an input"


@needs_node
def test_an_over_limit_list_never_reaches_the_job_endpoint():
    data = run_js("""
      let posted = 0;
      globalThis.fetch = () => { posted++; return Promise.resolve({ok: true, json: () => ({})}); };
      AC.accessions = Array.from({length: AC_MAX_ACCESSIONS + 1}, () => "NM_000546.6").join("\\n");
      await acRun();
      out.posted = posted;
      out.err = ACX.err && ACX.err.field;
    """)
    assert data["out"]["posted"] == 0, "an over-limit list must never reach /api/jobs"
    assert data["out"]["err"] == "accessions"


@needs_node
def test_a_second_submit_is_ignored_while_a_job_runs():
    data = run_js("""
      ACX.busy = true;
      let posted = 0;
      globalThis.fetch = () => { posted++; return Promise.resolve({ok: true, json: () => ({})}); };
      await acRun();
      out.whileBusy = posted;
      ACX.busy = false;
      AC.accessions = "";
      await acRun();
      out.afterInvalid = posted;
      out.err = ACX.err && ACX.err.field;
    """)
    assert data["out"]["whileBusy"] == 0 and data["out"]["afterInvalid"] == 0
    assert data["out"]["err"] == "accessions"


@needs_node
def test_the_run_key_changes_with_every_parameter_the_engine_reads():
    data = run_js("""
      AC.accessions = "NM_000546.6";
      out.base = acCurrentKey();
      const keys = {};
      for (const [k, v] of [["database", "refseq-nucleotide"], ["fetch_format", "fasta"],
                            ["strict_version", false], ["record", "LOCUS x\\nORIGIN\\n//\\n"],
                            ["accessions", "P04637"]]) {
        const old = AC[k];
        AC[k] = v;
        keys[k] = acCurrentKey();
        AC[k] = old;
      }
      out.keys = keys;
    """)
    o = data["out"]
    assert o["base"]
    for key, value in o["keys"].items():
        assert value != o["base"], f"{key} does not reach the engine key"


# --------------------------------------------------------------- formatting the engine's own output
@needs_node
def test_every_plan_is_printed_with_its_provider_and_policy():
    res = _result(record="")
    data = run_js("out.plans = acPlanLines(DATA.res); out.summary = acSummary(DATA.res);",
                  data={"res": res})
    plans = data["out"]["plans"]
    engine_plans = [p for e in res["requested"] for p in e["fetch"]]
    assert len(plans) == len(engine_plans) >= 3
    for got, want in zip(plans, engine_plans):
        assert got["download_url"] == want["download_url"]
        assert got["command"] == want["command"]
        assert got["policy"] == want["policy"]
    text = data["out"]["summary"]
    assert "hiçbiri çağrılmadı" in text
    for p in engine_plans:
        assert p["download_url"] in text
    # the ambiguous identifier gets one line per candidate
    assert sum(1 for p in plans if p["accession"] == "P04637") == 2


@needs_node
def test_every_match_status_the_engine_can_report_has_a_turkish_label():
    data = run_js("""
      out.labels = DATA.statuses.map(s => acMatchLabel(s));
      out.unknown = acMatchLabel("something_new");
      out.dbs = DATA.dbs.map(k => acDatabaseLabel(k));
    """, data={"statuses": ["matched", "matched_secondary", "version_mismatch", "version_differs",
                            "version_unknown", "missing", "not_checked", "unexpected_record"],
               "dbs": ["refseq-nucleotide", "refseq-protein", "insdc-nucleotide", "insdc-protein",
                       "uniprot", "uniprot-name", "pdb", "pdb-extended"]})
    o = data["out"]
    assert all(o["labels"]) and len(set(o["labels"])) == len(o["labels"])
    assert o["unknown"] == "something_new", "an unknown status is shown as-is, never swallowed"
    assert all(lbl and "-" not in lbl for lbl in o["dbs"]), o["dbs"]


@needs_node
def test_the_summary_states_plainly_when_no_record_was_supplied():
    res = _result(accessions="NM_000546.6", record="")
    text = run_js("out.t = acSummary(DATA.res);", data={"res": res})["out"]["t"]
    assert "Kayıt dosyası verilmedi" in text
    assert "yalnız biçim denetimi" in text


@needs_node
def test_the_summary_carries_the_provenance_and_the_integrity_verdict():
    res = _result(accessions="P99999", record="accession_uniprot.txt")
    text = run_js("out.t = acSummary(DATA.res);", data={"res": res})["out"]["t"]
    assert res["provenance"]["sha256"] in text
    assert "kendi sağlama değerleriyle uyumlu" in text
    assert "eşleşti" in text


@needs_node
def test_untrusted_record_text_is_escaped_everywhere_it_is_shown():
    evil = '"><img src=x onerror="alert(1)">'
    res = {
        "conditions": {"database": "auto", "fetch_format": "auto", "strict_version": True},
        "requested": [{"raw": evil, "accession": evil, "base": evil, "version": "", "candidates": [],
                       "database": "", "molecule": evil, "label": evil, "ambiguous": False,
                       "valid": False, "reason": evil, "notes": [evil], "forced": "",
                       "fetch": [{"database": evil, "database_label": evil, "provider": evil,
                                  "format": evil, "download_url": evil, "browser_url": evil,
                                  "filename": evil, "command": evil, "policy": evil,
                                  "alternatives": []}]}],
        "record_format": "genbank", "record_notes": [evil], "record_errors": [evil],
        "records": [{"source_format": "genbank", "name": evil, "accession": evil, "accessions": [evil],
                     "version": "", "description": evil, "organism": evil, "molecule": evil,
                     "declared_length": None, "declared_crc64": "", "date": evil, "keywords": evil,
                     "sequence": "ACGT", "review": ""}],
        "matches": [{"accession": evil, "status": "missing", "record_index": None,
                     "record_accession": evil, "record_version": "", "detail": evil}],
        "provenance": {"supplied": True, "format": "genbank", "bytes": 10, "sha256": evil,
                       "n_records": 1, "n_matched": 0, "note": evil,
                       "records": [{"index": 0, "accession": evil, "name": evil, "version": "",
                                    "date": evil, "molecule": evil, "length": 4,
                                    "sequence_sha256": evil, "crc64": evil,
                                    "integrity": {"checks": [{"name": evil, "declared": evil,
                                                              "computed": evil, "agree": False,
                                                              "note": evil}], "agree": False}}]},
        "summary": {"n_requested": 1, "n_valid": 0, "n_unrecognised": 1, "n_ambiguous": 0,
                    "n_records": 1, "n_matched": 0, "n_missing": 1, "n_version_problems": 0,
                    "databases": []},
        "advisories": [evil], "risks": [{"type": "unrecognised_accession", "message": evil,
                                         "subject": evil}],
        "n_advisories": 1, "network": "none",
    }
    data = run_js("""
      ACX.res = DATA.res; ACX.open = 0;
      out.ids = acIdTable(DATA.res);
      out.matches = acMatchTable(DATA.res);
      out.plans = acPlanView(DATA.res);
      out.records = acRecordView(DATA.res);
    """, data={"res": res})
    for key, html in data["out"].items():
        assert 'onerror="' not in html, key
        assert "<img" not in html, key
        assert "onerror=&quot;" in html or "&lt;img" in html, key


# --------------------------------------------------------------- privacy, locks and hand-offs
@needs_node
def test_only_the_three_preferences_reach_local_storage():
    """The accession list identifies a person's work and the record box carries sequence data: neither is
    written to browser storage. Asserted on the store itself, not on the code."""
    data = run_js("""
      AC.accessions = "NM_GIZLI99.1";
      AC.record = ">gizli\\nACGTACGTACGTACGT\\n";
      AC.database = "uniprot";
      AC.fetch_format = "fasta";
      AC.strict_version = false;
      acSave();
      out.stored = JSON.parse(localStorage.getItem(AC_KEY));
      out.keys = AC_SETTING_KEYS.slice();
    """)
    stored = data["out"]["stored"]
    assert sorted(stored) == sorted(data["out"]["keys"])
    assert stored["database"] == "uniprot" and stored["fetch_format"] == "fasta"
    assert stored["strict_version"] is False
    assert "accessions" not in stored and "record" not in stored
    raw = json.dumps(data["store"])
    assert "GIZLI" not in raw and "ACGT" not in raw and "gizli" not in raw


@needs_node
def test_settings_are_read_back_through_the_same_whitelist():
    seed = {"localbench-accession-v1": json.dumps({"database": "pdb", "fetch_format": "cif",
                                                "strict_version": False,
                                                "accessions": "NM_KACAK1.1",
                                                "record": ">kacak\nACGT", "nonsense": 1})}
    data = run_js("out.ac = {database: AC.database, fetch_format: AC.fetch_format, "
                  "strict_version: AC.strict_version, accessions: AC.accessions, record: AC.record, "
                  "nonsense: AC.nonsense === undefined ? null : AC.nonsense};", seed_local=seed)
    o = data["out"]["ac"]
    assert o["database"] == "pdb" and o["fetch_format"] == "cif" and o["strict_version"] is False
    assert o["accessions"] == "" and o["record"] == "" and o["nonsense"] is None


@needs_node
def test_a_parsed_record_is_handed_to_the_workbench_with_its_accession_in_the_name():
    res = _result(accessions="NM_999999.1", record="accession_genbank.gb")
    data = run_js("""
      ACX.res = DATA.res;
      acOpenRecordSequence(0);
      out.opened = globalThis.__opened || [];
      ACX.res = {records: [{accession: "X1", name: "x", version: "", sequence: "", description: ""}]};
      acOpenRecordSequence(0);
      out.after = (globalThis.__opened || []).length;
      out.toasts = globalThis.__toasts || [];
    """, data={"res": res})
    opened = data["out"]["opened"]
    assert len(opened) == 1
    text, kind = opened[0]
    assert kind == "accession_kayit"
    assert text.startswith(">NM_999999.1")
    assert res["records"][0]["sequence"] in text, "the letters are the file's own, unchanged"
    assert data["out"]["after"] == 1, "a record without a sequence is not opened"
    assert any("dizi yok" in t for t in data["out"]["toasts"])


@needs_node
def test_the_command_palette_entries_are_offered_with_their_reasons():
    data = run_js("""
      out.cold = accessionCommands().map(c => [c.l, c.off || null]);
      ACX.res = {summary: {}, requested: [], records: [], matches: [], provenance: {supplied: false},
                 risks: [], advisories: [], conditions: {}};
      out.warm = accessionCommands().map(c => [c.l, c.off || null]);
    """)
    cold = dict(data["out"]["cold"])
    warm = dict(data["out"]["warm"])
    assert len(cold) == 6
    assert all("Accession" in label for label in cold)
    copies = [label for label in cold if "panoya kopyala" in label]
    assert len(copies) == 2
    for label in copies:
        assert cold[label] == "hazır sonuç yok"
        assert warm[label] is None


# --------------------------------------------------------------- end to end against a live server
def test_the_panel_body_is_exactly_what_the_engine_accepts(base):
    """The params the browser validator produces are posted unchanged and must run: a key the engine does
    not know is rejected by /api/jobs, so this catches a drift between panel and spec."""
    record = (FIXTURES / "accession_genbank.gb").read_text(encoding="utf-8")
    data = run_js("""
      out.v = acValidateParams(Object.assign({}, AC, {accessions: DATA.accessions,
                                                      record: DATA.record}));
    """, data={"accessions": "NM_999999.1\nXX999999.1\nP04637", "record": record})
    v = data["out"]["v"]
    assert v["ok"] is True
    code, job = post_json(base, "/api/jobs", {"tool": "native.accession", "mode": "guided",
                                             "params": v["params"],
                                             "inputs": {"record": v["record"]}})
    assert code == 201, job
    for _ in range(400):
        if job["status"] not in ("queued", "running"):
            break
        time.sleep(0.15)
        _, _, body = get(base + "/api/jobs/" + job["id"])
        job = json.loads(body)
    assert job["status"] == "done", job
    res = job["results"]
    assert res["summary"]["n_requested"] == 3 and res["summary"]["n_records"] == 2
    assert res["network"].startswith("none")
    _, _, ev = get(base + "/api/jobs/" + job["id"] + "/evidence")
    assert json.loads(ev)["verification"]["status"] == "cross-checked"
    # the panel's own formatters run over the real envelope without throwing
    out = run_js("""
      ACX.res = DATA.res; ACX.open = 0;
      out.plans = acPlanLines(DATA.res).length;
      out.summary = acSummary(DATA.res).length;
      out.ids = acIdTable(DATA.res).length;
      out.records = acRecordView(DATA.res).length;
      out.matches = acMatchTable(DATA.res).length;
    """, data={"res": res})["out"]
    assert out["plans"] >= 3 and out["summary"] > 200
    assert out["ids"] > 0 and out["records"] > 0 and out["matches"] > 0


def test_the_formats_endpoint_serves_the_engine_rules_and_no_address(base):
    s, ct, body = get(base + "/api/native/accession/formats")
    assert s == 200 and "json" in ct
    doc = json.loads(body)
    from localbench.native import accession
    assert doc["network"] == "none"
    assert [f["key"] for f in doc["formats"]] == [p[0] for p in accession.PATTERNS]
    assert doc["databases"] == list(accession.DATABASES)
    assert doc["fetch_formats"] == list(accession.FETCH_FORMATS)
    assert sorted(doc["risk_types"]) == sorted(accession.RISK_TYPES)
    assert doc["limits"]["max_accessions"] == accession.MAX_ACCESSIONS
    # the rules travel with the reason, so a rejected accession can be explained
    assert all(f["rule"] for f in doc["formats"])
    assert set(doc["policies"]) == {"ncbi", "uniprot", "rcsb"}
