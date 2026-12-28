"""The verification strip: the independent check, stated in the result itself.

Until this component existed the evidence card was a download link at the foot of a panel, so the one thing the
workbench does that a tool catalogue does not — recompute every number in a second implementation — was invisible
unless you opened a JSON file. These tests pin the promises the strip makes on screen:

1. It never hides bad news: a disagreeing check opens the card, takes the loud styling and is listed first.
2. A check that did not run is always shown, with its reason, however many other rows there are.
3. Agreeing rows are capped, and the summary states the true number left out.
4. Only a named library with a version is credited as an independent reference; a check against the input itself
   is reported as such, so the "bağımsız" claim is never inflated.
5. Everything that reaches the page is escaped.

The real applications/web/static/labkit.js runs in node: nothing here re-implements the component.
"""
import json
import pathlib
import shutil
import subprocess

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
STATIC = ROOT / "applications" / "web" / "static"

needs_node = pytest.mark.skipif(shutil.which("node") is None, reason="node not available")

PRELUDE = """
  function $(){return null} function $$(){return []}
  function esc(s){return String(s==null?"":s).replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]))}
  function toast(){} function save(){} function render(){} function nav(){} function trMsg(s){return s}
  function api(){return Promise.resolve({})} function doc(){return null} function srcLabel(){return ""}
  var S={docs:{},order:[],active:null};
  var MSG_TR=[];
"""


def render(evidence, job="job-1", ev_err=None):
    """Return the HTML verifStrip() produces for this evidence record."""
    script = (
        "const vm=require('vm'),fs=require('fs');\n"
        "const ctx=vm.createContext({console});\n"
        f"vm.runInContext({json.dumps(PRELUDE)},ctx);\n"
        f"vm.runInContext(fs.readFileSync({json.dumps(str(STATIC / 'labkit.js'))},'utf8'),ctx);\n"
        f"ctx.EV={json.dumps(evidence)}; ctx.JOB={json.dumps(job)}; ctx.ERR={json.dumps(ev_err)};\n"
        'process.stdout.write(vm.runInContext("verifStrip(JOB, EV, ERR)",ctx));\n'
    )
    p = subprocess.run([shutil.which("node"), "-e", script], capture_output=True, text=True, encoding="utf-8")
    assert p.returncode == 0, p.stderr
    return p.stdout


def card(status, checks, **over):
    rec = {"evidence_id": "ev-test", "tool": {"id": "native.demo", "engine": "localbench 1.0"},
           "input": {"seq": {"sha256": "a" * 64, "records": 1, "residues": 9}}, "parameters": {"k": 1},
           "limitations": [], "unknowns": [], "provenance": {"sources": ["test"]},
           "verification": {"status": status, "release_validation": {"description": "sürüm doğrulaması"},
                            "checks": checks}}
    rec.update(over)
    return rec


def agreeing(n, name="tm_c"):
    return [{"name": name, "subject": f"primer_{i + 1}", "executed": True, "agree": True,
             "engine_value": 54 + i / 100, "reference_value": 54 + i / 100, "tolerance": "absolute 0.05 °C",
             "reference": "Biopython 1.85 MeltingTemp.Tm_NN"} for i in range(n)]


NOT_RUN = {"name": "alignment_score", "executed": False, "agree": None,
           "reason": "no reference sequence was given, so nothing was aligned", "reference": None}
DISAGREES = {"name": "rmsd", "subject": "mobile onto target", "executed": True, "agree": False,
             "engine_value": 1.21, "reference_value": 3.99, "tolerance": "exact",
             "reference": "Biopython 1.85 SVDSuperimposer (Kabsch/SVD)"}


# --------------------------------------------------------------- bad news is never quiet
@needs_node
def test_a_disagreement_opens_itself_and_is_listed_before_every_agreeing_check():
    html = render(card("disagreement", agreeing(4) + [DISAGREES]))
    assert "verifs-bad" in html and "<details" in html and " open" in html
    # Compare inside the table only: the summary chip above it also reads "UYUMSUZ", and matching that instead
    # would let a reordering of the rows pass unnoticed.
    body = html.split("<tbody>")[1].split("</tbody>")[0]
    assert body.index("UYUMSUZ") < body.index("uyumlu"), "the disagreeing row must come first"
    assert "3.99" in html and "1.21" in html, "both numbers are shown, not just a verdict"


@needs_node
def test_an_agreeing_run_stays_closed_and_quiet():
    html = render(card("cross-checked", agreeing(3)))
    assert "verifs-bad" not in html
    assert '<details class="verifs">' in html, "no 'open': the result page keeps its calm"


# --------------------------------------------------------------- a check that did not run is still reported
@needs_node
def test_a_check_that_did_not_run_is_shown_with_its_reason_even_past_the_cap():
    html = render(card("cross-checked", agreeing(40) + [NOT_RUN]))
    assert "çalıştırılmadı" in html
    assert "referans dizi verilmedi" in html, "a plain Turkish summary of why"
    assert "no reference sequence was given" in html, "and the engine's own words, kept verbatim"


@needs_node
def test_agreeing_rows_are_capped_and_the_summary_states_how_many_were_left_out():
    html = render(card("cross-checked", agreeing(14)))
    assert html.count('class="verif-name"') == 5, "only five agreeing rows are drawn"
    assert "ve 9 değer daha" in html and "JSON" in html, "the rest are counted, and the full list is one click away"


@needs_node
def test_nothing_is_summarised_away_when_everything_fits():
    html = render(card("cross-checked", agreeing(5)))
    assert "değer daha" not in html


# --------------------------------------------------------------- the independence claim is not inflated
@needs_node
def test_a_check_against_the_input_itself_is_not_credited_as_an_independent_implementation():
    own = [{"name": "sequences_preserved", "executed": True, "agree": True, "engine_value": 9,
            "reference_value": 9, "tolerance": "exact", "reference": "the input sequences themselves (exact)"}]
    html = render(card("cross-checked", agreeing(2) + own))
    assert "2 değer Biopython 1.85 ile bağımsız olarak doğrulandı" in html
    assert "1 değer girdiyle tutarlı" in html
    assert "girdinin kendisi" in html


@needs_node
def test_a_card_with_no_outside_reference_at_all_does_not_claim_independence():
    own = [{"name": "residues", "executed": True, "agree": True, "engine_value": 9, "reference_value": 9,
            "tolerance": "exact", "reference": "length of parsed input (exact)"}]
    html = render(card("cross-checked", own))
    assert "bağımsız olarak doğrulandı" not in html
    assert "girdiyle tutarlı" in html and "ikinci uygulama çalışmadı" in html


# --------------------------------------------------------------- the record reads in Turkish, unchanged underneath
@needs_node
def test_tolerances_are_read_in_turkish():
    html = render(card("cross-checked", agreeing(1)))
    assert "kabul payı: mutlak 0,05 °C" in html and "absolute 0.05" not in html


@needs_node
def test_an_untranslated_tolerance_is_shown_as_the_engine_wrote_it():
    checks = agreeing(1)
    checks[0]["tolerance"] = "some tolerance nobody mapped"
    html = render(card("cross-checked", checks))
    assert "some tolerance nobody mapped" in html, "never drop the record because the interface lacks a phrase"


# --------------------------------------------------------------- everything on the page is escaped
@needs_node
def test_every_field_that_reaches_the_page_is_escaped():
    checks = agreeing(1)
    checks[0]["subject"] = "<script>alert(1)</script>"
    checks[0]["engine_value"] = "<img src=x onerror=alert(2)>"
    bad = dict(NOT_RUN, reason="<svg onload=alert(3)>")
    rec = card("cross-checked", checks + [bad])
    rec["tool"]["id"] = "<b>native.x</b>"
    html = render(rec)
    # The property that matters is that no payload reaches the page as a live tag. Text such as "onerror="
    # surviving inside an escaped "&lt;img …&gt;" is inert, so the assertion looks for raw angle brackets.
    for payload in ("<script", "<img", "<svg", "<b>native.x"):
        assert payload not in html, payload
    assert "&lt;script&gt;" in html and "&lt;svg onload=" in html


# --------------------------------------------------------------- a missing card is reported, never invented
@needs_node
def test_a_missing_evidence_record_is_reported_and_never_faked():
    assert render(None, ev_err=None).strip() == ""
    html = render(None, ev_err="motor kanıt üretemedi")
    assert "Kanıt kaydı oluşturulamadı" in html and "motor kanıt üretemedi" in html
    assert "uyumlu" not in html
