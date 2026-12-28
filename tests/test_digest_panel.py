"""The digest + virtual gel panel (applications/web/static/digest.js).

Three things are pinned here:

1. Coordinates. The engine reports a recognition site as a 1-based inclusive span and a cut as a 0-based
   "between bases" position; a SeqViz annotation needs a 0-based start and a 1-based end. The conversion is
   checked against a digest the engine itself computed, so the drawing and the engine cannot drift apart,
   and a site that crosses the origin of a circular molecule stays a wrapped annotation.

2. Who computes the science. The panel never searches for a site: every number it shows comes from a
   native.restriction job, and the viewer is still handed enzymes: []. The only thing the browser computes
   is the y coordinate of a band from the Rf the engine reported.

3. The client-side guards agree with the engine (enzyme spelling, the 20-enzyme ceiling), so the form
   refuses what the server would refuse, with the same catalogue.

The pure helpers run in node; the HTTP checks use the real server fixture from test_ui.py.
"""
import json
import pathlib
import re
import shutil
import subprocess
import sys

import pytest

from test_ui import base, get          # noqa: F401  (pytest fixture)

ROOT = pathlib.Path(__file__).resolve().parents[1]
STATIC = ROOT / "applications" / "web" / "static"
sys.path.insert(0, str(ROOT / "engine"))

PRELUDE = """
  var T = SeqTools;
  function $(){return null} function $$(){return []}
  function esc(s){return String(s)} function toast(){} function save(){} function render(){}
  function download(){} function addDoc(){return "d1"} function trMsg(s){return s}
  function api(){return Promise.resolve({})}
  var S={docs:{},order:[],active:null,view:"map",mode:"guided"};
"""


def run_js(expr, files=("plasmid.js", "digest.js")):
    """Load static modules in node (page stubbed out) and return whatever `expr` puts in out."""
    loads = ";".join(f"vm.runInContext(fs.readFileSync({json.dumps(str(STATIC / f))},'utf8'),ctx)"
                     for f in ("seqtools.js",) + tuple(files))
    js = f"""
const vm=require('vm'),fs=require('fs');
const store={{}};
const web=s=>({{getItem:k=>s[k]||null,setItem:(k,v)=>s[k]=String(v),removeItem:k=>{{delete s[k]}}}});
const ctx={{localStorage:web(store),console,setTimeout}};
ctx.globalThis=ctx;vm.createContext(ctx);
vm.runInContext("var MSG_TR=[];",ctx);
{loads};
vm.runInContext({json.dumps(PRELUDE)},ctx);
vm.runInContext({json.dumps(expr)},ctx);
console.log(JSON.stringify(ctx.out));"""
    r = subprocess.run(["node", "-e", js], capture_output=True, text=True, encoding="utf-8")
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


needs_node = pytest.mark.skipif(shutil.which("node") is None, reason="node not available")


def digest_result(seq, enzymes, circular, ladder="1kb", min_visible=20):
    """The very result the browser would receive, computed by the engine itself."""
    from localbench.native import restriction
    return restriction.TOOL.run({"enzymes": enzymes, "circular": circular, "ladder": ladder,
                                 "min_visible": min_visible}, {"sequence": seq})


def demo_plasmid():
    from localbench.native import examples_data
    return examples_data.plasmid_sequence()


# --------------------------------------------------------------- the module reaches the page
def test_digest_module_is_served_and_loaded_before_app(base):
    s, ct, body = get(base + "/static/digest.js")
    assert s == 200 and "javascript" in ct and "renderDigest" in body
    _, _, index = get(base + "/")
    assert index.index("/static/digest.js") < index.index("/static/app.js")
    assert index.index("/static/plasmid.js") < index.index("/static/digest.js")
    assert "https://" not in body and "http://" not in body.replace('"http://www.w3.org/2000/svg"', "")


def test_map_view_hosts_the_panel_without_requiring_it():
    pm = (STATIC / "plasmid.js").read_text(encoding="utf-8")
    assert 'id="pm-digest"' in pm                                   # the container the panel renders into
    assert 'typeof renderDigest === "function"' in pm               # optional module: the map works without it
    assert 'typeof dgMapAnnotations === "function"' in pm
    css = (STATIC / "app.css").read_text(encoding="utf-8")
    assert ".dg-gel svg" in css and ".dg-form" in css


def test_client_guards_match_the_engine():
    from localbench.native import restriction
    dg = (STATIC / "digest.js").read_text(encoding="utf-8")
    assert f"DG_MAX_ENZYMES = {restriction.MAX_ENZYMES};" in dg
    ladders = set(re.findall(r'"?([A-Za-z0-9]+)"?: "[^"]*işaretçi[^"]*"', dg)) | {"none"}
    assert set(restriction.LADDERS) <= ladders


# --------------------------------------------------------------- enzyme field
@needs_node
def test_enzyme_field_is_split_and_normalised_like_the_engine():
    from localbench.native import restriction
    known = sorted(restriction.ENZYMES)
    cases = ["EcoRI,HindIII", "ecori hindiii", "EcoRI;EcoRI,  BamHI", " ", "EcoRI,Nope1,Nope1"]
    out = run_js(f"this.out={json.dumps(cases)}.map(s=>dgParseEnzymes(s,{json.dumps(known)}));")
    assert out[0]["names"] == ["EcoRI", "HindIII"] and out[0]["unknown"] == []
    assert out[1]["names"] == ["EcoRI", "HindIII"]                  # case-insensitive, catalogue spelling kept
    assert out[2]["names"] == ["EcoRI", "BamHI"]                    # de-duplicated, order kept
    assert out[3]["names"] == [] and out[3]["unknown"] == []
    assert out[4]["names"] == ["EcoRI"] and out[4]["unknown"] == ["Nope1"]
    for case, js in zip(cases, out):
        if js["names"] and not js["unknown"]:
            assert restriction.parse_enzymes(case) == js["names"], case
    too_many = ",".join(known[: restriction.MAX_ENZYMES + 1])
    assert run_js(f"this.out=dgParseEnzymes({json.dumps(too_many)},{json.dumps(known)});")["tooMany"] is True


# --------------------------------------------------------------- engine result -> map annotations
@needs_node
def test_cut_sites_are_drawn_where_the_engine_found_them():
    seq = demo_plasmid()
    res = digest_result(seq, "EcoRI,BamHI", True)
    out = run_js("this.out=dgCutAnnotations(" + json.dumps(res) + ");")
    cutting = [h for h in res["hits"] if h["cuts"]]
    assert len(out) == len(cutting) == 7
    for a, h in zip(out, cutting):
        assert a["start"] == h["start"] - 1                          # GenBank-style 1-based -> SeqViz 0-based
        assert a["end"] == ((h["end"] - 1) % res["length"]) + 1
        assert a["end"] - a["start"] == len(h["site"])                # the block is the recognition site itself
        assert seq[a["start"]:a["end"]] == h["site"]
        assert a["name"].startswith(h["enzyme"]) and str(h["cut_top"] + 1) in a["name"]
        assert a["type"] == "rea_cut"
    assert {a["name"].split(" ")[0] for a in out} == {"EcoRI", "BamHI"}
    colours = {a["name"].split(" ")[0]: a["color"] for a in out}
    assert colours["EcoRI"] != colours["BamHI"]


@needs_node
def test_a_site_crossing_the_origin_stays_a_wrapped_annotation():
    """GAATTC laid across the origin: the engine reports end > length, the annotation must wrap instead."""
    seq = "AATTC" + "GGGGGGGGGGGGGGGGGGGG" + "G"
    res = digest_result(seq, "EcoRI", True)
    assert [h["start"] for h in res["hits"]] == [26] and res["hits"][0]["end"] == 31 > len(seq)
    out = run_js("this.out=dgCutAnnotations(" + json.dumps(res) + ");")
    assert len(out) == 1 and out[0]["start"] == 25 and out[0]["end"] == 5
    assert out[0]["start"] > out[0]["end"]                            # SeqViz reads this as "crosses the origin"


@needs_node
def test_a_site_that_cannot_cut_is_never_drawn():
    """BsaI near a linear end: the site exists but the cut falls off the molecule, so no block is drawn."""
    res = digest_result("GGTCTCAAAAAAAAAA" + "TTTTTTTTTTGGTCTC", "BsaI", False)
    found = [h for h in res["hits"]]
    assert len(found) == 2 and [h["cuts"] for h in found] == [True, False]
    out = run_js("this.out=dgCutAnnotations(" + json.dumps(res) + ");")
    assert len(out) == 1 and out[0]["start"] == 0


@needs_node
def test_cut_sites_reach_the_viewer_without_switching_its_own_search_on():
    seq = demo_plasmid()
    res = digest_result(seq, "EcoRI", True)
    d = {"id": "d1", "ver": 1, "name": "p", "seq": seq, "type": "dna", "circular": True,
         "features": [{"key": "CDS", "location": {"raw": "201..1100", "strand": 1},
                       "qualifiers": [["label", "cdsA"]]}]}
    out = run_js("const r=" + json.dumps(res) + ";const d=" + json.dumps(d) + ";"
                 "const extra=dgCutAnnotations(r);const p=pmSeqVizProps(d,'circular',extra);"
                 "this.out={n:p.annotations.length,enz:p.enzymes,tr:p.translations,"
                 "types:p.annotations.map(a=>a.type),plain:pmSeqVizProps(d,'circular').annotations.length};")
    assert out["enz"] == [] and out["tr"] == []          # the viewer still computes nothing itself
    assert out["plain"] == 1                             # without a digest the map is exactly as before
    assert out["n"] == 1 + 4 and out["types"].count("rea_cut") == 4


# --------------------------------------------------------------- virtual gel
@needs_node
def test_gel_geometry_follows_the_rf_the_engine_computed():
    res = digest_result(demo_plasmid(), "EcoRI,HindIII,BamHI", True)
    geo = run_js("this.out=dgGelGeometry(" + json.dumps(res) + ");")
    assert [l["kind"] for l in geo["lanes"]] == ["ladder", "sample"]
    assert [b["label"] for b in geo["lanes"][1]["bands"]] == [str(s) for s in res["fragment_sizes"]]
    run = geo["bottom"] - geo["top"]
    for lane, src in ((geo["lanes"][0], res["gel"]["ladder_bands"]), (geo["lanes"][1], res["gel"]["bands"])):
        for band, b in zip(lane["bands"], src):
            assert abs(band["y"] - (geo["top"] + b["rf"] * run)) < 0.01       # y is Rf, nothing else
        ys = [b["y"] for b in lane["bands"]]
        assert ys == sorted(ys)                                              # bigger fragments stay higher
        assert geo["top"] <= min(ys) and max(ys) <= geo["bottom"]
        labels = [b["labelY"] for b in lane["bands"]]                        # only the text is spaced out
        assert all(b - a >= 11 for a, b in zip(labels, labels[1:]))
        assert all(b["labelY"] >= b["y"] + 9 for b in lane["bands"])
    assert geo["lanes"][0]["x"] < geo["lanes"][1]["x"]
    assert geo["model"] == res["gel"]["model"] and geo["rangeBp"] == res["gel"]["range_bp"]
    # a long record name is shortened for the lane header, never drawn past the edge of the gel
    long_name = run_js("this.out=[dgLaneName('sentetik-ornek-plazmit'),dgLaneName('pUC19'),dgLaneName('  ')];")
    assert long_name == ["sentetik-ornek-…", "pUC19", "örnek"]
    assert len(long_name[0]) == 16


@needs_node
def test_co_migrating_and_hidden_fragments_are_marked_not_invented():
    """Two almost equal fragments share one band; a 17 bp fragment is under the visible limit and only listed."""
    res = digest_result("A" * 400 + "GAATTC" + "A" * 394 + "GAATTC" + "A" * 12, "EcoRI", False)
    assert sorted(f["length"] for f in res["fragments"]) == [17, 400, 401]     # EcoRI cuts G^AATTC
    out = run_js("const r=" + json.dumps(res) + ";this.out={geo:dgGelGeometry(r),svg:dgGelSvg(r),"
                 "sum:dgSummary(r),rows:dgFragmentRows(r)};")
    sample = out["geo"]["lanes"][1]["bands"]
    assert len(sample) == 1 and sample[0]["label"] == "401 + 400" and sample[0]["co"] is True
    assert out["geo"]["hidden"] == [17]
    assert "401 + 400 ●" in out["svg"]
    assert "3 parça" in out["sum"] and "1 parça jelde çizilemeyecek kadar kısa" in out["sum"]
    assert [r[3] for r in out["rows"]] == [401, 400, 17]          # every fragment is still in the table


@needs_node
def test_gel_svg_is_self_contained_and_escapes_the_name():
    res = digest_result("A" * 200 + "GAATTC" + "A" * 200, "EcoRI", False)
    res = dict(res, name='<script>"evil"')
    svg = run_js("this.out=dgGelSvg(" + json.dumps(res) + ");")
    assert svg.startswith('<svg xmlns="http://www.w3.org/2000/svg"') and svg.endswith("</svg>")
    assert "<script>" not in svg and "&lt;script&gt;" in svg and "&quot;evil&quot;" in svg
    assert "http" not in svg.replace('"http://www.w3.org/2000/svg"', "")      # no external reference
    assert svg.count("<rect") >= 4 and ">205 + 201" in svg            # the two fragments EcoRI really leaves


@needs_node
def test_an_uncut_molecule_is_shown_as_one_band_with_the_engine_warning():
    res = digest_result("A" * 500, "EcoRI,HindIII", True)
    assert res["n_cuts"] == 0 and res["fragments"][0]["form"] == "circular"
    out = run_js("const r=" + json.dumps(res) + ";this.out={geo:dgGelGeometry(r),sum:dgSummary(r),"
                 "rows:dgFragmentRows(r),ann:dgCutAnnotations(r)};")
    assert out["ann"] == []
    bands = out["geo"]["lanes"][1]["bands"]
    assert len(bands) == 1 and bands[0]["label"] == "500"
    assert "0 kesim" in out["sum"] and out["rows"][0][4] == "dairesel"
    assert out["rows"][0][5] == "kapalı halka (uç yok)"             # an uncut plasmid has no end to describe
    linear = digest_result("A" * 500, "EcoRI", False)
    lrows = run_js("this.out=dgFragmentRows(" + json.dumps(linear) + ");")
    assert lrows[0][4] == "doğrusal" and lrows[0][5] == "molekül ucu"


# --------------------------------------------------------------- fragment table
@needs_node
def test_fragment_table_reports_the_ends_the_engine_described():
    seq = demo_plasmid()
    res = digest_result(seq, "EcoRI,PstI", True)
    rows = run_js("this.out=dgFragmentRows(" + json.dumps(res) + ");")
    assert len(rows) == len(res["fragments"])
    assert sum(r[3] for r in rows) == res["length"]                # the table still covers the whole molecule
    for row, f in zip(rows, res["fragments"]):
        assert (row[1], row[2], row[3]) == (f["start"], f["end"], f["length"])
        assert f["left_end"]["enzyme"] in row[5] and f["left_end"]["end"] in row[5]
        assert f["left_end"]["overhang_seq"] in row[5]
        assert f["right_end"]["enzyme"] in row[6]
    wrapped = [r for r in rows if r[1] > r[2]]
    assert len(wrapped) == 1 and wrapped[0][7] == "başlangıcı aşar"
