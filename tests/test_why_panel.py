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

# A prelude the drawer can actually render into: a host element, a scripted fetch and a fake AbortController.
# The fake controller records the abort but never rejects the pending promise, which is the case the review
# found: the answer for job A is already on its way back when job B's drawer opens.
DRAWER = """
  function $(){return null} function $$(){return []}
  function esc(s){return String(s)} function trMsg(s){return s}
  function api(){return Promise.resolve({})}
  var WHYHOST={innerHTML:"",querySelectorAll:function(){return []},appendChild:function(){}};
  var document={getElementById:function(){return WHYHOST},createElement:function(){return WHYHOST},
                body:{appendChild:function(){}}};
  function AbortController(){this.signal={aborted:false};this.abort=function(){this.signal.aborted=true}}
  var CALLS=[];
  function reply(data,code){return {status:code||200,ok:(code||200)<400,statusText:"",
                                    json:function(){return Promise.resolve(data)}}}
  function fetch(url,opts){var e={job:JSON.parse(opts.body).job_id,res:null};CALLS.push(e);
    return new Promise(function(res){e.res=res})}
  function tick(){return new Promise(function(r){setTimeout(r,0)})}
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
Promise.resolve(vm.runInContext({json.dumps(expr)},ctx)).then(function(){{
  console.log(JSON.stringify(ctx.out));}},function(e){{console.error(e);process.exit(3)}});"""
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
    assert 'JSON.stringify({ job_id: req.job, question: req.q })' in src   # the request carries an id, no text


# --------------------------------------------------------------- pure helpers
@needs_node
def test_every_connector_reason_has_a_sentence_and_an_action():
    from localbench.ai import connector      # noqa: F401  (the reasons this UI must cover)
    out = run_js("this.out={};['not_configured','disabled','not_running','model_missing','timeout',"
                 "'bad_response','refused','remote_model','tool_not_allowed','hede'].forEach(function(r){"
                 "this.out[r]=whyReasonText(r)},this);")
    assert "ollama serve" in out["not_running"] and "ollama pull" in out["model_missing"]
    assert "127.0.0.1" in out["refused"] and "config/ai.json" in out["not_configured"]
    assert "bu makinede değil" in out["remote_model"]
    src = (ROOT / "engine" / "localbench" / "ai" / "connector.py").read_text(encoding="utf-8")
    raised = set(re.findall(r'AIError\(\s*"([a-z_]+)"', src)) | {"refused"}      # LoopbackOnly's own reason
    assert raised <= set(out), raised - set(out)            # every reason the connector can report has words
    assert all(v and len(v) > 12 for v in out.values())
    assert "hede" in out["hede"]                           # an unknown reason is shown, not swallowed


@needs_node
def test_every_drop_reason_is_translated_with_its_detail():
    out = run_js("this.out={a:whyProblemText('no_citation'),b:whyProblemText('unknown_citation:R99'),"
                 "c:whyProblemText('too_many_citations:5'),d:whyProblemText('number_not_in_evidence:72,5'),"
                 "e:whyProblemText('number_without_citation'),f:whyProblemText(''),"
                 "g:whyProblemText('empty_claim'),h:whyProblemText('verdict_not_in_evidence:çalışır'),"
                 "i:whyProblemText('number_word_not_in_evidence:elli'),"
                 "j:whyProblemText('verification_not_in_evidence:reference-only')};")
    assert out["a"] == "kanıt kimliği yok" and out["b"].endswith("R99")
    assert "5 satır" in out["c"] and out["d"].endswith("72,5")
    assert out["e"] == "atıfsız sayı" and out["f"] == ""
    assert "satırı boş" in out["g"] and out["h"].endswith("çalışır")
    assert out["i"].endswith("elli") and out["j"].endswith("reference-only")
    assert all(v for k, v in out.items() if k != "f")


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


@needs_node
def test_a_reply_is_accepted_only_for_the_drawer_that_asked_for_it():
    out = run_js("this.out={"
                 "same:whyAccepts({open:true,seq:3,job:'A'},{seq:3,job:'A'}),"
                 "other_job:whyAccepts({open:true,seq:3,job:'B'},{seq:3,job:'A'}),"
                 "superseded:whyAccepts({open:true,seq:4,job:'A'},{seq:3,job:'A'}),"
                 "closed:whyAccepts({open:false,seq:3,job:'A'},{seq:3,job:'A'}),"
                 "nothing:whyAccepts(null,null)};")
    assert out == {"same": True, "other_job": False, "superseded": False, "closed": False, "nothing": False}


# --------------------------------------------------------------- the drawer in motion
@needs_node
def test_the_answer_for_one_job_never_lands_in_another_jobs_drawer():
    """The review's finding: on a 20-180 s wait, opening a second job while the first is pending is normal use."""
    out = run_js("""
      WHYX.status={available:true,enabled:true};
      this.out={};
      var O=this.out;
      (async function(){
        whyOpen('job-A','native.primer'); await tick();
        whyOpen('job-B','native.primer'); await tick();
        O.asked=CALLS.map(function(c){return c.job});
        CALLS[0].res(reply({status:'ok',kept:1,dropped:0,evidence_id:'ev-a',
                            segments:[{text:'A SATIRI',kept:true,citations:['R1']}]}));
        await tick(); await tick();
        O.after_a={job:WHYX.job,out:WHYX.out};
        CALLS[1].res(reply({status:'ok',kept:1,dropped:0,evidence_id:'ev-b',
                            segments:[{text:'B SATIRI',kept:true,citations:['R1']}]}));
        await tick(); await tick();
        O.after_b={job:WHYX.job,text:WHYX.out&&WHYX.out.segments[0].text,busy:WHYX.busy};
      })()""", prelude=DRAWER)
    assert out["asked"] == ["job-A", "job-B"]
    assert out["after_a"] == {"job": "job-B", "out": None}       # A's late answer is dropped, not printed
    assert out["after_b"] == {"job": "job-B", "text": "B SATIRI", "busy": False}


@needs_node
def test_a_switched_off_layer_sends_no_request_and_disables_the_buttons():
    out = run_js("""
      WHYX.status={available:false,enabled:false,reason:'disabled',message:'config/ai.json: enabled false'};
      WHYX.open=true; WHYX.job='job-A';
      this.out={};
      var O=this.out;
      (async function(){
        await whyAsk(); await tick();
        O.calls=CALLS.length; O.enabled=whyEnabled();
        whyRender(); O.html=WHYHOST.innerHTML;
      })()""", prelude=DRAWER)
    assert out["calls"] == 0 and out["enabled"] is False
    assert out["html"].count("disabled") == 3                    # one per question button
    assert "kapalı" in out["html"]
    assert "enabled false" not in out["html"]                    # the server's own wording is not printed


@needs_node
def test_the_fixed_questions_still_work_while_no_model_server_is_running():
    """Y1: they are answered from the card by rule, so a missing model server must not disable them."""
    out = run_js("""
      WHYX.status={available:false,enabled:true,reason:'not_running'};
      WHYX.open=true; WHYX.job='job-A';
      this.out={};
      var O=this.out;
      (async function(){
        whyAsk(); await tick();
        O.calls=CALLS.length; O.enabled=whyEnabled();
        O.busy_html=WHYHOST.innerHTML;                  /* waiting for the answer: buttons off meanwhile */
        CALLS[0].res(reply({status:'ok',source:'rule',kept:1,dropped:0,evidence_id:'ev-a',
                            segments:[{text:'tm_c = 59.83 °C',kept:true,citations:['R1']}]}));
        await tick(); await tick();
        O.html=WHYHOST.innerHTML;
      })()""", prelude=DRAWER)
    assert out["calls"] == 1 and out["enabled"] is True
    assert out["busy_html"].count("disabled") == 3
    assert out["html"].count("disabled") == 0
    assert "tm_c = 59.83" in out["html"] and "model kullanılmadı" in out["html"]


@needs_node
def test_a_drawer_opened_before_the_model_server_started_is_not_locked_until_a_reload():
    """Y2: 64c9778 gated every request on a status snapshot taken once, so "ollama serve" changed nothing."""
    out = run_js("""
      WHYX.status={available:false,enabled:true,reason:'not_running'};   /* server was down when it opened */
      WHYX.open=true; WHYX.job='job-A'; WHYX.err={reason:'not_running'};
      this.out={};
      var O=this.out;
      (async function(){
        await whyRetry(); await tick();           /* the user started the server and pressed "Yeniden dene" */
        O.calls=CALLS.length; O.asked=CALLS.map(function(c){return c.job}); O.err=WHYX.err;
      })()""", prelude=DRAWER)
    assert out["calls"] == 1 and out["asked"] == ["job-A"]
    assert out["err"] is None


@needs_node
def test_the_retry_button_is_offered_whenever_the_panel_reports_a_failure():
    out = run_js("WHYX.status={available:false,enabled:false,reason:'disabled'};WHYX.open=true;"
                 "this.out={body:whyBody()};", prelude=DRAWER)
    assert 'id="why-retry"' in out["body"] and "Yeniden dene" in out["body"]


@needs_node
def test_an_available_server_with_the_layer_off_is_still_off():
    out = run_js("this.out={off:(function(){WHYX.status={available:true,enabled:false};return whyEnabled()})(),"
                 "on:(function(){WHYX.status={available:true};return whyEnabled()})(),"
                 "none:(function(){WHYX.status=null;return whyEnabled()})()};", prelude=DRAWER)
    assert out == {"off": False, "on": True, "none": False}


@needs_node
def test_a_refused_line_shows_its_reason_and_not_its_text():
    """A dropped entry is the one place a model sentence could still reach the screen; it carries no text."""
    out = run_js("""
      WHYX.status={available:true,enabled:true}; WHYX.open=true; WHYX.busy=false;
      WHYX.out={status:'ok',kept:1,dropped:1,evidence_id:'ev-0123456789ab',model:'qwen2.5:3b',latency_s:12.3,
        claims:[{id:'R1',text:'tm_c = 59.83 °C',subject:'forward_primer'}],
        segments:[{text:'tm_c = 59.83 °C',subject:'forward_primer',kept:true,citations:['R1']},
                  {text:'UYDURULMUS CUMLE 72 °C',kept:false,citations:['R1'],
                   problems:['number_not_in_evidence:72']}]};
      this.out={body:whyBody()};""", prelude=DRAWER)
    body = out["body"]
    assert "UYDURULMUS" not in body and "72" not in body.split("why-drop", 1)[0]
    assert "kanıtta geçmeyen sayı: 72" in body
    assert "tm_c = 59.83 °C" in body and "forward_primer" in body


@needs_node
def test_a_live_error_outranks_an_older_status_line_and_neither_ones_wording_is_printed():
    """The model server's own text never reaches the screen: a reason code is mapped, a body is not shown."""
    out = run_js("""
      WHYX.status={available:true,enabled:false,reason:'not_running',message:'eski durum satiri'};
      WHYX.open=true; WHYX.busy=false; WHYX.out=null;
      WHYX.err={reason:'timeout',message:'zaman asimi 180 s'};
      this.out={body:whyBody()};""", prelude=DRAWER)
    assert "süre sınırı" in out["body"]                          # the live error, in our own words
    assert "zaman asimi 180 s" not in out["body"] and "eski durum satiri" not in out["body"]


@needs_node
def test_an_http_failure_is_mapped_to_a_fixed_sentence_instead_of_the_servers_body():
    """Second review, minor: a 500 body's first 200 characters were printed as if they were an answer."""
    out = run_js("""
      this.out={};
      var O=this.out;
      O.codes=[whyHttpReason(404,{}),whyHttpReason(409,{}),whyHttpReason(400,{}),
               whyHttpReason(500,{error:'Traceback ... KeyError'}),
               whyHttpReason(400,{reason:'tool_not_allowed'}),
               whyHttpReason(400,{reason:'bad_question'})];
      O.texts=O.codes.map(whyReasonText);
      WHYX.status={available:true,enabled:true}; WHYX.open=true; WHYX.busy=false; WHYX.out=null;
      WHYX.err={reason:'server_error'};
      O.body=whyBody();""", prelude=DRAWER)
    # Third review, minor: a bare 400 used to be shown as "this tool is not supported" whatever it was about.
    # The server names the reason now; an unnamed 400 gets the neutral sentence instead of the wrong one.
    assert out["codes"] == ["job_not_found", "job_not_finished", "server_error", "server_error",
                            "tool_not_allowed", "bad_question"]
    assert all(t and "(" not in t for t in out["texts"])         # every one of them has its own sentence
    assert "Traceback" not in out["body"] and "sunucu günlüğünde" in out["body"]


@needs_node
def test_the_first_question_does_not_wait_for_the_model_server_to_be_probed():
    """Third review, minor: with no server listening the probe costs ~2 s, and the reader waited it out for an
    answer the card already held. The question now goes out after the *unprobed* configuration; the probe, which
    only words the note at the bottom, is still in flight while the answer is rendered."""
    probe_never_answers = DRAWER + """
      var APIS=[]; var PROBE={res:null};
      function api(u){APIS.push(String(u));
        if(String(u).indexOf('probe=0')>=0){return Promise.resolve({enabled:true,available:null,probed:false})}
        return new Promise(function(r){PROBE.res=r});}
    """
    out = run_js("""
      this.out={};
      var O=this.out;
      (async function(){
        whyOpen('job-A','native.primerqc'); await tick();
        O.apis=APIS.slice(); O.calls=CALLS.length;
        CALLS[0].res(reply({status:'ok',source:'rule',kept:1,dropped:0,evidence_id:'ev-a',
                            segments:[{text:'çift Tm farkı 13.74 °C',kept:true,citations:['W3']}]}));
        await tick(); await tick();
        O.html=WHYHOST.innerHTML; O.probe_outstanding=(PROBE.res!==null);
      })()""", prelude=probe_never_answers)
    assert out["apis"] == ["/api/ai/status?probe=0", "/api/ai/status"]
    assert out["calls"] == 1                                 # asked, not queued behind the probe
    assert out["probe_outstanding"] is True                  # the answer is on screen while it is still open
    assert "13.74" in out["html"] and "model kullanılmadı" in out["html"]


@needs_node
def test_the_late_probe_does_not_redraw_a_drawer_that_already_shows_an_answer():
    """Fourth review, minor: with no server listening the probe answers ~2 s after the reader got the answer,
    and the redraw it triggered replaced the whole drawer -- closing an opened "Kartın bütün kanıt satırları"
    list and moving the keyboard focus out of it. The probe only words the note shown when there is *no*
    answer, so it redraws then and only then."""
    counting_host = """
      function $(){return null} function $$(){return []}
      function esc(s){return String(s)} function trMsg(s){return s}
      var WRITES=0;
      var WHYHOST={querySelectorAll:function(){return []},appendChild:function(){}};
      Object.defineProperty(WHYHOST,'innerHTML',{get:function(){return this._h||""},
        set:function(v){this._h=v;WRITES++}});
      var document={getElementById:function(){return WHYHOST},createElement:function(){return WHYHOST},
                    body:{appendChild:function(){}}};
      function AbortController(){this.signal={aborted:false};this.abort=function(){this.signal.aborted=true}}
      var CALLS=[]; var PROBE={res:null};
      function reply(data,code){return {status:code||200,ok:(code||200)<400,statusText:"",
                                        json:function(){return Promise.resolve(data)}}}
      function fetch(url,opts){var e={job:JSON.parse(opts.body).job_id,res:null};CALLS.push(e);
        return new Promise(function(res){e.res=res})}
      function api(u){if(String(u).indexOf('probe=0')>=0){
          return Promise.resolve({enabled:true,available:null,probed:false})}
        return new Promise(function(r){PROBE.res=r})}
      function tick(){return new Promise(function(r){setTimeout(r,0)})}
    """
    out = run_js("""
      this.out={};
      var O=this.out;
      (async function(){
        whyOpen('job-A','native.primer'); await tick();
        CALLS[0].res(reply({status:'ok',source:'rule',kept:1,dropped:0,evidence_id:'ev-a',claims:[],
                            segments:[{text:'tm_c = 54.55 °C',kept:true,citations:['R1']}]}));
        await tick(); await tick();
        O.before=WRITES; O.answered=WHYHOST.innerHTML.indexOf('54.55')>=0;
        PROBE.res({enabled:true,available:false,probed:true,reason:'not_running'});
        await tick(); await tick();
        O.after=WRITES; O.still=WHYHOST.innerHTML.indexOf('54.55')>=0;

        /* same drawer, nothing on screen yet: here the probe is the only thing that can word the note */
        whyOpen('job-B','native.primer'); await tick();
        var w=WRITES;
        CALLS[1].res(reply({status:'unavailable',reason:'not_running'},503));
        await tick(); await tick();
        var w2=WRITES;
        PROBE.res({enabled:true,available:false,probed:true,reason:'not_running'});
        await tick(); await tick();
        O.redrew_without_answer=(WRITES>w2) && (w2>w);
      })()""", prelude=counting_host)
    assert out["answered"] is True
    assert out["after"] == out["before"]       # the reader's drawer was left exactly as it was
    assert out["still"] is True
    assert out["redrew_without_answer"] is True


@needs_node
def test_a_rule_answer_is_shown_whole_and_not_cut_at_the_fourth_row():
    """Z1: the model arm's cap was cutting the rule answer, so a pair planted with defects looked clean."""
    rows = ("[{text:'W SATIRI 1',kept:true,citations:['W1']},{text:'W SATIRI 2',kept:true,citations:['W2']},"
            "{text:'W SATIRI 3',kept:true,citations:['W3']}]"
            ".concat(Array.from({length:14},function(_,i){"
            "return {text:'R SATIRI '+(i+1),kept:true,citations:['R'+(i+1)]}}))")
    out = run_js("""
      WHYX.status={available:false,enabled:true,reason:'not_running'}; WHYX.open=true; WHYX.busy=false;
      WHYX.out={status:'ok',source:'rule',kept:17,dropped:0,evidence_id:'ev-0123456789ab',claims:[],
        segments:""" + rows + """};
      this.out={body:whyBody()};""", prelude=DRAWER)
    body = out["body"]
    assert body.count("why-seg") == 17 and "W SATIRI 3" in body and "R SATIRI 14" in body
    assert "satır gösterilmedi</summary>" not in body       # nothing was dropped, so nothing is hidden
    assert "17 kanıt satırı gösterildi, 0 gösterilmedi" in body


# --------------------------------------------------------------- GET /api/ai/status
def test_the_unprobed_status_answers_from_the_configuration_without_touching_the_model_server(base):
    """?probe=0 is the panel's pre-question read: configuration only, no connection attempt, so 'available' is
    None -- "not asked", which is not the same answer as "no"."""
    s, _, body = get(base + "/api/ai/status?probe=0")
    assert s == 200
    st = json.loads(body)
    assert st["probed"] is False
    assert set(st["rule_questions"]) == {"neden", "guven", "eksik"}
    if st["enabled"]:
        assert st["available"] is None and st["reason"] is None
        assert "127.0.0.1" in json.dumps(st.get("endpoint") or {})
    else:
        assert st["available"] is False and st["reason"]    # a configuration refusal is still a final answer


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
    if code == 503:                                        # only the off switch gets here now
        assert out["status"] == "unavailable" and out["reason"] and out["message"]
        assert out["text"] == "" and out["claims"]
    else:
        # Y1: the endpoint's three questions are answered from the card, so this needs no model server and
        # claims no generation time.
        assert out["status"] in ("ok", "refused", "no_evidence")
        assert out["kept"] + out["dropped"] == len(out["segments"])
        assert out["source"] == "rule" and out["model"] is None and out["latency_s"] == 0.0
        ids = {c["id"] for c in out["claims"]}
        assert all(set(s["citations"]) <= ids for s in out["segments"] if s["kept"])
    assert out["evidence_id"].startswith("ev-") and out["tool"] == "native.primer"


def test_each_fixed_question_points_at_the_kind_of_row_it_asks_about(base):
    """Y1, end to end: the verification question must reach V1 whether or not a model is installed."""
    jid = primer_job(base)
    seen = {}
    for q in ("neden", "guven", "eksik"):
        code, out = post(base, "/api/why", {"job_id": jid, "question": q})
        if code == 503:
            pytest.skip("the AI layer is switched off in this checkout's config/ai.json")
        seen[q] = [s["citations"][0] for s in out["segments"] if s["kept"]]
    assert seen["guven"] == ["V1"]
    # Z1: "neden" opens with the card's warnings, if it has any, and then its result rows -- and none of them is
    # cut off: the answer is the whole selection, not its first four lines.
    assert seen["neden"] and all(c[0] in "WR" for c in seen["neden"])
    assert [c for c in seen["neden"] if c.startswith("R")]
    assert seen["neden"] == sorted(seen["neden"], key=lambda c: (c[0] != "W", seen["neden"].index(c)))
    assert seen["eksik"] and all(c[0] in "LU" for c in seen["eksik"])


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
    assert out["reason"] == "tool_not_allowed"


def test_an_unknown_job_and_an_unknown_question_are_plain_client_errors(base):
    """Each one names its own reason: a bare 400 was shown to the reader as "this tool is not supported"."""
    code, out = post(base, "/api/why", {"job_id": "job-does-not-exist"})
    assert code == 404 and out["reason"] == "job_not_found"
    jid = primer_job(base)
    code, out = post(base, "/api/why", {"job_id": jid, "question": "serbest soru"})
    assert code == 400 and "question must be one of" in out["error"] and out["reason"] == "bad_question"


def test_the_assistant_is_reachable_only_from_this_machine(base):
    """The two new endpoints inherit the server's loopback and same-origin guards, like every other route."""
    req = urllib.request.Request(base + "/api/why", json.dumps({"job_id": "x"}).encode(),
                                 {"Content-Type": "application/json", "Origin": "http://evil.test"})
    with pytest.raises(urllib.error.HTTPError) as e:
        urllib.request.urlopen(req)
    assert e.value.code == 403
