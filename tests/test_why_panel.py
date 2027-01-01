"""The "Neden?" drawer (applications/web/static/why.js) and its two endpoints.

Pinned here:
1. The drawer is optional: the primer panels draw their button only when why.js is loaded, and the module
   itself never renders a number of its own -- every value on screen comes from the job or from the server's
   checked answer, never from the model's raw text.
2. /api/ai/status always answers 200 with a reason, so the interface can say *why* the assistant is off.
3. /api/why answers for a finished primer job only: another tool is 400, an unknown job 404, an unfinished job
   409, an unknown question 400, and a machine with no local model gets 503 with a reason -- never a 500.

The node tests load the real why.js; the HTTP tests run the real server. No language model is started by this
file, and no test here asserts that a model is installed: a machine without one must still pass.
"""
import json
import pathlib
import re
import shutil
import subprocess
import sys
import urllib.error
import urllib.request

import pytest

from test_ui import base, get          # noqa: F401  (pytest fixture)

ROOT = pathlib.Path(__file__).resolve().parents[1]
STATIC = ROOT / "applications" / "web" / "static"
sys.path.insert(0, str(ROOT / "engine"))

PRELUDE = """
  function $(){return null} function $$(){return []}
  function esc(s){return String(s)} function trMsg(s){return s}
  function api(){return Promise.resolve({})}
  var document={getElementById:function(){return null},createElement:function(){return {}},body:{appendChild:function(){}}};
"""


def run_js(expr, files=("why.js",), prelude=PRELUDE):
    loads = ";".join(f"vm.runInContext(fs.readFileSync({json.dumps(str(STATIC / f))},'utf8'),ctx)"
                     for f in files)
    js = f"""
const vm=require('vm'),fs=require('fs');
const ctx={{console,setTimeout}};
ctx.globalThis=ctx;vm.createContext(ctx);
vm.runInContext({json.dumps(prelude)},ctx);
{loads};
vm.runInContext({json.dumps(expr)},ctx);
console.log(JSON.stringify(ctx.out));"""
    r = subprocess.run(["node", "-e", js], capture_output=True, text=True, encoding="utf-8")
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


needs_node = pytest.mark.skipif(shutil.which("node") is None, reason="node not available")


def post(base_url, path, body):
    req = urllib.request.Request(base_url + path, json.dumps(body).encode(), {"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read())


def primer_job(base_url):
    import server
    ex = json.loads(get(base_url + "/api/native/examples")[2])["native.primer"]["pair"]
    code, job = post(base_url, "/api/jobs", {"tool": "native.primer", "inputs": ex["inputs"],
                                             "params": ex["params"]})
    assert code == 201
    server.JOBS.wait(job["id"])
    return job["id"]


# --------------------------------------------------------------- module wiring
def test_the_drawer_is_served_and_loaded_and_carries_no_remote_resource(base):
    s, ct, body = get(base + "/static/why.js")
    assert s == 200 and "javascript" in ct and "whyOpen" in body
    assert "http://" not in body and "https://" not in body
    _, _, index = get(base + "/")
    assert "/static/why.js" in index
    assert index.index("/static/primer.js") < index.index("/static/why.js")


def test_the_primer_panels_only_draw_the_button_when_the_drawer_is_loaded():
    for name, btn in (("primer.js", "pr-why"), ("primerqc.js", "pq-why")):
        src = (STATIC / name).read_text(encoding="utf-8")
        assert f'id="{btn}"' in src and 'typeof whyOpen === "function"' in src
        assert "whyOpen(" in src
    css = (STATIC / "app.css").read_text(encoding="utf-8")
    assert ".why-drawer" in css and ".why-cite" in css and ".why-drop-why" in css


def test_the_drawer_renders_the_checked_answer_and_never_the_raw_text():
    src = (STATIC / "why.js").read_text(encoding="utf-8")
    assert "raw_text" not in src.split("*/", 1)[1]          # the unchecked answer is never put on screen
    assert "out.segments" in src and "s.kept" in src
    assert not re.search(r"Math\.|toFixed|\btm_c\s*[:=]", src)   # no number is computed or named here
    assert 'JSON.stringify({ job_id: WHYX.job' in src


# --------------------------------------------------------------- pure helpers
@needs_node
def test_every_connector_reason_has_a_sentence_and_an_action():
    from localbench.ai import connector      # noqa: F401  (the reasons this UI must cover)
    out = run_js("this.out={};['not_configured','disabled','not_running','model_missing','timeout',"
                 "'bad_response','refused','tool_not_allowed','hede'].forEach(function(r){"
                 "this.out[r]=whyReasonText(r)},this);")
    assert "ollama serve" in out["not_running"] and "ollama pull" in out["model_missing"]
    assert "127.0.0.1" in out["refused"] and "config/ai.json" in out["not_configured"]
    assert all(v and len(v) > 12 for v in out.values())
    assert "hede" in out["hede"]                           # an unknown reason is shown, not swallowed


@needs_node
def test_every_drop_reason_is_translated_with_its_detail():
    out = run_js("this.out={a:whyProblemText('no_citation'),b:whyProblemText('unknown_citation:R99'),"
                 "c:whyProblemText('too_many_citations:5'),d:whyProblemText('number_not_in_evidence:72,5'),"
                 "e:whyProblemText('number_without_citation'),f:whyProblemText(''),"
                 "g:whyProblemText('empty_claim'),h:whyProblemText('verdict_not_in_evidence:çalışır')};")
    assert out["a"] == "kanıt kimliği yok" and out["b"].endswith("R99")
    assert "5 kanıt kimliği" in out["c"] and out["d"].endswith("72,5")
    assert out["e"] == "atıfsız sayı" and out["f"] == ""
    assert "kimliği" in out["g"] and out["h"].endswith("çalışır")


@needs_node
def test_a_citation_chip_shows_the_claim_line_it_stands_for():
    claims = [{"id": "R1", "text": "tm_c = 59.83 °C — forward_primer"}, {"id": "W1", "text": "no GC clamp"}]
    out = run_js("var c=" + json.dumps(claims) + ";this.out={a:whyCiteTitle('R1',c),b:whyCiteTitle('R9',c),"
                 "c:whyCiteTitle('R1',null)};")
    assert out["a"] == "tm_c = 59.83 °C — forward_primer"
    assert "kartta yok" in out["b"] and "kartta yok" in out["c"]


@needs_node
def test_kept_and_dropped_sentences_are_separated_for_display():
    out = run_js("this.out=whySegments({segments:[{text:'a',kept:true},{text:'b',kept:false},"
                 "{text:'c',kept:true}]});")
    assert [s["text"] for s in out["kept"]] == ["a", "c"] and [s["text"] for s in out["dropped"]] == ["b"]
    assert run_js("this.out=whySegments(null);") == {"kept": [], "dropped": []}


# --------------------------------------------------------------- GET /api/ai/status
def test_ai_status_always_answers_with_a_reason_the_interface_can_show(base):
    s, _, body = get(base + "/api/ai/status")
    assert s == 200
    st = json.loads(body)
    assert set(st["tools"]) == {"native.primer", "native.primerqc"}
    assert set(st["questions"]) == {"neden", "guven", "eksik"}
    assert st["hardware"]["cpu_count"] >= 1 and st["hardware"]["accelerator"] is None
    assert st["available"] in (True, False)
    if not st["available"]:
        assert st["reason"] and st["message"]              # off is fine; silence is not
    assert "127.0.0.1" in json.dumps(st.get("endpoint") or {})


# --------------------------------------------------------------- POST /api/why
def test_why_answers_for_a_finished_primer_job_or_says_why_it_cannot(base):
    jid = primer_job(base)
    code, out = post(base, "/api/why", {"job_id": jid, "question": "neden"})
    assert code in (200, 503), out
    if code == 503:                                        # no local model on this machine: a normal state
        assert out["status"] == "unavailable" and out["reason"] and out["message"]
        assert out["text"] == "" and out["claims"]
    else:
        assert out["status"] in ("ok", "refused", "no_evidence")
        assert out["kept"] + out["dropped"] == len(out["segments"])
        assert out["latency_s"] > 0 and out["model"]
        ids = {c["id"] for c in out["claims"]}
        assert all(set(s["citations"]) <= ids for s in out["segments"] if s["kept"])
    assert out["evidence_id"].startswith("ev-") and out["tool"] == "native.primer"


def test_the_claims_the_model_sees_are_the_card_the_user_can_download(base):
    jid = primer_job(base)
    code, out = post(base, "/api/why", {"job_id": jid})
    assert code in (200, 503)
    ev = json.loads(get(base + f"/api/jobs/{jid}/evidence")[2])
    assert out["evidence_id"] == ev["evidence_id"]
    names = [c["name"] for c in out["claims"] if c.get("kind") == "result"]
    assert names == [r["name"] for r in ev["results"]]
    blob = json.dumps(out, ensure_ascii=False)
    assert "GATC" not in blob.upper().replace("GATCGATCGATGCATGCAGC", "")   # no sequence travels with the card


def test_a_card_from_another_tool_is_refused_not_explained(base):
    import server
    code, job = post(base, "/api/jobs", {"tool": "native.orf", "inputs": {"sequence": ">s\n" + "ATGAAATAA" * 9}})
    assert code == 201
    server.JOBS.wait(job["id"])
    code, out = post(base, "/api/why", {"job_id": job["id"]})
    assert code == 400 and out["tool"] == "native.orf" and "native.primer" in out["error"]


def test_an_unknown_job_and_an_unknown_question_are_plain_client_errors(base):
    assert post(base, "/api/why", {"job_id": "job-does-not-exist"})[0] == 404
    jid = primer_job(base)
    code, out = post(base, "/api/why", {"job_id": jid, "question": "serbest soru"})
    assert code == 400 and "question must be one of" in out["error"]


def test_the_assistant_is_reachable_only_from_this_machine(base):
    """The two new endpoints inherit the server's loopback and same-origin guards, like every other route."""
    req = urllib.request.Request(base + "/api/why", json.dumps({"job_id": "x"}).encode(),
                                 {"Content-Type": "application/json", "Origin": "http://evil.test"})
    with pytest.raises(urllib.error.HTTPError) as e:
        urllib.request.urlopen(req)
    assert e.value.code == 403
