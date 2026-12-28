"""The map view (applications/web/static/plasmid.js).

Two things are pinned here, because both are easy to break silently:

1. Coordinates. A GenBank location is 1-based and inclusive; SeqViz annotations are 0-based with a 1-based
   end; Open Vector Editor ranges are 0-based and inclusive at both ends. The conversion is checked against
   locations parsed by the server itself (engine/localbench/formats.py), so the view and the engine cannot drift
   apart, and a feature that cannot be drawn as one block is listed instead of being drawn wrongly.

2. Who computes the science. The viewer is handed enzymes: [] and translations: [], and nothing enables its
   NCBI fetch or its Google-Fonts load. Cut sites and reading frames must come from the engine, with a job
   record behind them.

The pure helpers run in node; the HTTP checks use the real server fixture from test_ui.py.
"""
import json
import pathlib
import shutil
import subprocess
import sys

import pytest

from test_ui import base, get          # noqa: F401  (pytest fixture)

ROOT = pathlib.Path(__file__).resolve().parents[1]
STATIC = ROOT / "applications" / "web" / "static"
sys.path.insert(0, str(ROOT / "engine"))

# labkit.js registers its own message translations in app.js's table while loading
BEFORE = "var MSG_TR=[];"
PRELUDE = """
  var T = SeqTools;
  function $(){return null} function $$(){return []}
  function esc(s){return String(s)} function toast(){} function save(){} function render(){}
  function download(){} function addDoc(){return "d1"}
  var S={docs:{},order:[],active:null};
"""


def run_js(expr, files=("plasmid.js",)):
    """Load static modules in node (page stubbed out) and return whatever `expr` puts in out."""
    loads = ";".join(f"vm.runInContext(fs.readFileSync({json.dumps(str(STATIC / f))},'utf8'),ctx)"
                     for f in ("seqtools.js",) + tuple(files))
    js = f"""
const vm=require('vm'),fs=require('fs');
const store={{}};
const web=s=>({{getItem:k=>s[k]||null,setItem:(k,v)=>s[k]=String(v),removeItem:k=>{{delete s[k]}}}});
const ctx={{localStorage:web(store),console}};
ctx.globalThis=ctx;vm.createContext(ctx);
vm.runInContext({json.dumps(BEFORE)},ctx);
{loads};
vm.runInContext({json.dumps(PRELUDE)},ctx);
vm.runInContext({json.dumps(expr)},ctx);
console.log(JSON.stringify(ctx.out));"""
    r = subprocess.run(["node", "-e", js], capture_output=True, text=True, encoding="utf-8")
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


needs_node = pytest.mark.skipif(shutil.which("node") is None, reason="node not available")

GENBANK = """LOCUS       pTEST                     60 bp    DNA     circular SYN 22-DEC-2026
DEFINITION  synthetic test record.
FEATURES             Location/Qualifiers
     source          1..60
     CDS             4..30
                     /label="cdsA"
     misc_feature    complement(40..50)
                     /note="back"
     terminator      join(55..60,1..3)
     CDS             join(4..9,20..25)
                     /gene="split"
     misc_feature    <1..12
ORIGIN
        1 atgcatgcat gcatgcatgc atgcatgcat gcatgcatgc atgcatgcat
       51 gcatgcatgc
//
"""


def genbank_record():
    from localbench import formats
    warnings, errors, report = [], [], formats._report()
    records = formats.read_genbank(GENBANK, warnings, errors, report)
    assert len(records) == 1 and not errors, (errors, warnings)
    r = records[0]
    return {"id": "d1", "name": r["name"], "seq": r["sequence"], "type": "dna",
            "circular": r["circular"], "features": r["features"]}


# --------------------------------------------------------------- the module reaches the page
def test_map_module_is_served_and_loaded_before_app(base):
    s, ct, body = get(base + "/static/plasmid.js")
    assert s == 200 and "javascript" in ct and "renderPlasmid" in body
    _, _, index = get(base + "/")
    assert index.index("/static/plasmid.js") < index.index("/static/app.js")
    assert "https://" not in body and "http://" not in body.replace('"http://www.w3.org/2000/svg"', "")


def test_app_reaches_the_map_view():
    app = (STATIC / "app.js").read_text(encoding="utf-8")
    assert 'S.view === "map"' in app and "renderPlasmid" in app
    # Reached from the bench, not from the rail: this tool acts on the document that is open, so it is
    # listed by instruments() and its button carries data-ins, not data-nav. Still one click, and the
    # route itself is unchanged.
    assert 'id: "map"' in app and 'nav("map")' in app and 'where === "map"' in app


# --------------------------------------------------------------- locations
@needs_node
def test_view_parses_locations_exactly_as_the_engine_does():
    """pmParseLoc must agree with formats._parse_location, field for field."""
    from localbench import formats
    cases = ["1..100", "complement(5..9)", "42", "complement(42)", "join(1..10,20..30)",
             "complement(join(1..10,20..30))", "join(complement(1..10),20..30)", "order(1..5,7..9)",
             "<1..50", "100..>200", "join(55..60,1..3)", ""]
    out = run_js("this.out=" + json.dumps(cases) + ".map(pmParseLoc);")
    for raw, js in zip(cases, out):
        assert js == formats._parse_location(raw), raw


@needs_node
def test_only_locations_that_can_be_drawn_honestly_become_blocks():
    spans = run_js("""this.out=[
      pmSpan({raw:"4..30",strand:1},60,true),
      pmSpan({raw:"complement(40..50)",strand:-1},60,true),
      pmSpan({raw:"7",strand:1},60,true),
      pmSpan({raw:"join(55..60,1..3)",strand:1},60,true),
      pmSpan({raw:"join(55..60,1..3)",strand:1},60,false),
      pmSpan({raw:"join(4..9,20..25)",strand:1},60,true),
      pmSpan({raw:"<1..12",strand:1},60,true),
      pmSpan({raw:"50..90",strand:1},60,true),
      pmSpan({raw:"",strand:1},60,true)];""")
    assert spans[0] == {"ok": True, "start": 3, "end": 30, "direction": 1, "wrapped": False}
    assert spans[1] == {"ok": True, "start": 39, "end": 50, "direction": -1, "wrapped": False}
    assert spans[2] == {"ok": True, "start": 6, "end": 7, "direction": 1, "wrapped": False}
    assert spans[3] == {"ok": True, "start": 54, "end": 3, "direction": 1, "wrapped": True}
    assert spans[4]["ok"] is False and "doğrusal" in spans[4]["reason"]
    assert spans[5]["ok"] is False and "join" in spans[5]["reason"]
    assert spans[6]["ok"] is False and "belirsiz" in spans[6]["reason"]
    assert spans[7]["ok"] is False and "sınırları" in spans[7]["reason"]
    assert spans[8]["ok"] is False


@needs_node
def test_a_record_parsed_by_the_engine_draws_the_spans_the_engine_reported():
    d = genbank_record()
    out = run_js("this.out=pmAnnotations(" + json.dumps(d) + ");")
    drawn = [(a["name"], a["start"], a["end"], a["direction"], a["type"]) for a in out["annotations"]]
    assert drawn == [("cdsA", 3, 30, 1, "CDS"),                   # sorted by start; GenBank 4..30 -> 3, 30
                     ("back", 39, 50, -1, "misc_feature"),
                     ("terminator", 54, 3, 1, "terminator")]      # join(55..60,1..3): crosses the origin
    assert "source" not in {a["type"] for a in out["annotations"]}          # whole record: never drawn
    skipped = {(s["name"], s["raw"]): s["reason"] for s in out["skipped"]}
    assert set(skipped) == {("split", "join(4..9,20..25)"), ("misc_feature", "<1..12")}
    assert "join" in skipped[("split", "join(4..9,20..25)")]
    assert "belirsiz" in skipped[("misc_feature", "<1..12")]


@needs_node
def test_feature_name_comes_from_the_usual_qualifiers_in_order():
    out = run_js("""this.out=[
      pmLabel({key:"CDS",qualifiers:[["note","n"],["gene","g"],["label","l"]]}),
      pmLabel({key:"CDS",qualifiers:[["note","n"],["gene","g"]]}),
      pmLabel({key:"CDS",qualifiers:[["translation","MKV"]]}),
      pmLabel({key:"promoter",qualifiers:[]}),
      pmLabel({key:"CDS",qualifiers:[["label",""]]})];""")
    assert out == ["l", "g", "CDS", "promoter", "CDS"]


# --------------------------------------------------------------- what the viewers are handed
@needs_node
def test_viewer_is_never_asked_to_compute_the_science():
    d = genbank_record()
    out = run_js("const p=pmSeqVizProps(" + json.dumps(d) + ',"circular");'
                 "this.out={props:p,sanitised:seqVizOptions(p),"
                 'linear:pmSeqVizProps(' + json.dumps(d) + ',"linear")};',
                 files=("plasmid.js", "labkit.js"))
    p = out["props"]
    assert p["enzymes"] == [] and p["translations"] == []      # cut sites / reading frames come from the engine
    assert "accession" not in p and p["disableExternalFonts"] is True
    assert p["viewer"] == "circular" and p["showComplement"] is False and p["seq"] == d["seq"]
    assert out["linear"]["viewer"] == "linear" and out["linear"]["showComplement"] is True
    assert out["sanitised"]["disableExternalFonts"] is True and "accession" not in out["sanitised"]
    assert len(p["annotations"]) == 3 and all(set(a) == {"name", "start", "end", "direction", "color", "type"}
                                              for a in p["annotations"])


@needs_node
def test_editor_gets_the_same_spans_one_base_shorter_at_the_end():
    """OVE ranges are inclusive at both ends, SeqViz ends are exclusive; the view must not mix them up."""
    d = genbank_record()
    out = run_js("this.out={ove:pmOveData(" + json.dumps(d) + "),sv:pmSeqVizProps(" + json.dumps(d) + ',"circular")};')
    ove = {f["name"]: f for f in out["ove"]["features"]}
    sv = {a["name"]: a for a in out["sv"]["annotations"]}
    assert set(ove) == set(sv)
    for name, f in ove.items():
        assert f["start"] == sv[name]["start"] and f["end"] == sv[name]["end"] - 1, name
    assert ove["back"]["forward"] is False and ove["back"]["strand"] == -1
    assert ove["cdsA"]["forward"] is True
    assert out["ove"]["circular"] is True and out["ove"]["sequence"] == d["seq"]
    assert ove["terminator"]["start"] > ove["terminator"]["end"]       # still crosses the origin


@needs_node
def test_gc_is_counted_over_real_bases_only():
    out = run_js('this.out=[pmStats({id:"x",seq:"ACGTACGT",features:[],circular:true}),'
                 'pmStats({id:"x",seq:"ACGTNNRY",features:[]}),'
                 'pmStats({id:"x",seq:"",features:[]})];')
    assert out[0]["length"] == 8 and out[0]["gcPct"] == 50.0 and out[0]["ambiguous"] == 0
    assert out[0]["circular"] is True
    assert out[1]["length"] == 8 and out[1]["acgt"] == 4 and out[1]["gcPct"] == 50.0 and out[1]["ambiguous"] == 4
    assert out[2]["gcPct"] is None


@needs_node
def test_synthetic_example_is_deterministic_and_draws_both_cases():
    out = run_js("const a=pmDemo(),b=pmDemo();this.out={same:a.seq===b.seq,len:a.seq.length,"
                 "bases:/^[ACGT]+$/.test(a.seq),ann:pmAnnotations(a),circular:a.circular};")
    assert out["same"] and out["len"] == 3000 and out["bases"] and out["circular"]
    assert len(out["ann"]["annotations"]) == 6          # source is not drawn
    assert len(out["ann"]["skipped"]) == 2              # one join, one fuzzy end
    wrapped = [a for a in out["ann"]["annotations"] if a["start"] >= a["end"]]
    assert len(wrapped) == 1 and wrapped[0]["type"] == "terminator"
