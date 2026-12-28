"""The workbench's browser storage (applications/web/static/app.js).

README states a privacy rule: DNA and primer sequences are never written to ``localStorage``; only a few
view preferences are kept there. These tests hold the real code to that promise, by loading app.js itself
in node over a fake ``localStorage`` and reading back what it actually wrote:

1. A document's sequence, its edit history, a DNA tool parameter and the job list never reach storage.
2. A record written by an older build (which stored the whole state) is purged on load, not merely ignored.
3. Every panel's storage key is swept: none of them accepts sequence text.

The panels own the same rule and state it in their own words; this file is the one that checks the shared
workbench state, which is where every open document lives.
"""
from __future__ import annotations

import json
import pathlib
import shutil
import subprocess
import tempfile

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
STATIC = ROOT / "applications" / "web" / "static"

needs_node = pytest.mark.skipif(shutil.which("node") is None, reason="node not available")

# A sequence nobody should ever find in browser storage, and a name that identifies its owner.
SECRET = "GATTACAGATTACACCCGGGTTTAAACGGCCGGCCAATTGCATGCATGCA"
SECRET_NAME = "hasta_ornegi_12345"

# app.js installs document-level listeners and calls init() as it loads, so the context needs a small DOM.
# fetch never settles: init() then parks on its first await instead of rendering into a DOM that is not here.
HARNESS = """
const vm = require('vm'), fs = require('fs');
const store = %(seed)s;
const web = s => ({ getItem: k => (k in s ? s[k] : null), setItem: (k, v) => { s[k] = String(v); },
                    removeItem: k => { delete s[k]; } });
const el = () => ({ style: {}, classList: { add() {}, remove() {}, toggle() {}, contains: () => false },
                    appendChild() {}, setAttribute() {}, removeAttribute() {}, addEventListener() {},
                    querySelector: () => null, querySelectorAll: () => [], closest: () => null,
                    getAttribute: () => null, remove() {}, focus() {}, innerHTML: "", textContent: "" });
const ctx = {
  console, setTimeout, clearTimeout, setInterval, clearInterval, innerWidth: 1400, innerHeight: 900,
  localStorage: web(store), navigator: {}, location: { href: "http://127.0.0.1:8770/" },
  addEventListener() {}, removeEventListener() {}, requestAnimationFrame() {},
  btoa: s => Buffer.from(s, 'binary').toString('base64'),
  document: { addEventListener() {}, removeEventListener() {}, querySelector: () => null,
              querySelectorAll: () => [], createElement: el, createElementNS: el,
              body: el(), documentElement: el(), head: el() },
  fetch: () => new Promise(() => {}),
};
ctx.window = ctx; ctx.globalThis = ctx; vm.createContext(ctx);
%(loads)s;
vm.runInContext("(async()=>{ const out={}; " + %(expr)s + "; globalThis.out=out; })()", ctx)
  .then(() => console.log(JSON.stringify({ out: ctx.out, store })))
  .catch(e => { console.error(e); process.exit(3); });
"""


def run_app(expr: str, seed: dict | None = None, files=("seqtools.js", "app.js")) -> dict:
    """Run `expr` against the real app.js source in node, over a fake localStorage."""
    loads = ";".join(
        f"vm.runInContext(fs.readFileSync({json.dumps(str(STATIC / f))},'utf8'),ctx)" for f in files
    )
    js = HARNESS % {"seed": json.dumps(seed or {}), "loads": loads, "expr": json.dumps(expr)}
    work = pathlib.Path(tempfile.mkdtemp())
    script = work / "run.js"
    script.write_text(js, encoding="utf-8")
    r = subprocess.run(["node", str(script)], capture_output=True, text=True, encoding="utf-8")
    assert r.returncode == 0, f"node failed:\n{r.stderr}"
    return json.loads(r.stdout)


@needs_node
def test_the_workbench_writes_no_sequence_to_lasting_storage():
    """A document, its history, a DNA parameter and the job list are all kept out of localStorage."""
    res = run_app(f"""
      S.docs = {{ d1: {{ id: "d1", name: {json.dumps(SECRET_NAME)}, desc: "gizli klinik dizi",
                        seq: {json.dumps(SECRET)}, ver: 2, type: "dna",
                        history: [{{ ver: 1, seq: {json.dumps(SECRET)}, note: "ilk" }}] }} }};
      S.order = ["d1"]; S.active = "d1"; S.sel = {{ a: 3, b: 9 }}; S.caret = 7;
      S.params["native.mutagenesis"] = {{ new_bases: {json.dumps(SECRET)}, position: 12 }};
      S.jobs = [{{ id: "job-1", tool: "native.primer", docId: "d1", ver: 2, status: "done" }}];
      S.canvas.items = [{{ docId: "d1", x: 10, y: 20 }}];
      S.mode = "expert"; S.density = "s"; S.pane = "insp";
      save();
      await new Promise(r => setTimeout(r, 250));      // save() is debounced by 120 ms
      out.raw = localStorage.getItem("localbench-v2");
    """)
    raw = res["out"]["raw"]
    assert raw is not None, "preferences should still be saved"

    # The whole stored blob, as a string: no sequence, no owner name, no job or document identifier.
    assert SECRET not in raw
    assert SECRET_NAME not in raw
    assert "gizli klinik dizi" not in raw
    assert "job-1" not in raw
    assert "new_bases" not in raw

    stored = json.loads(raw)
    assert set(stored) <= {"v", "mode", "density", "colors", "showTracks", "tool", "inspTab",
                           "pane", "resultsAll", "canvas"}
    for gone in ("docs", "order", "active", "sel", "caret", "anchor", "jobs", "params"):
        assert gone not in stored, f"{gone} must not be persisted"
    assert set(stored["canvas"]) == {"open", "ratio", "pan"}       # no items, no links
    # the preferences themselves did survive, which is the whole point of still writing anything
    assert stored["mode"] == "expert" and stored["density"] == "s" and stored["pane"] == "insp"

    # and the same holds for everything the run left in storage, not just that one key
    assert SECRET not in json.dumps(res["store"])


@needs_node
def test_a_sequence_left_by_an_older_build_is_removed_from_storage_on_load():
    """Older builds stored the whole state. Loading the page must delete that data, not just ignore it."""
    legacy = {
        "v": 2, "mode": "expert", "density": "s", "colors": "class", "tool": "native.primer",
        "docs": {"d1": {"id": "d1", "name": SECRET_NAME, "seq": SECRET, "ver": 1,
                        "history": [{"ver": 1, "seq": SECRET}]}},
        "order": ["d1"], "active": "d1",
        "params": {"native.mutagenesis": {"new_bases": SECRET}},
        "jobs": [{"id": "job-9", "docId": "d1"}],
        "canvas": {"open": True, "ratio": 0.5, "pan": {"x": 5, "y": 6}, "items": [{"docId": "d1"}]},
    }
    res = run_app(
        'out.raw = localStorage.getItem("localbench-v2"); out.mode = S.mode; out.docs = Object.keys(S.docs).length;',
        seed={"localbench-v2": json.dumps(legacy)},
    )
    raw = res["out"]["raw"]

    # purged at load time, with no save() and no user action
    assert SECRET not in raw and SECRET_NAME not in raw and "job-9" not in raw
    stored = json.loads(raw)
    assert "docs" not in stored and "params" not in stored and "jobs" not in stored
    assert "items" not in stored["canvas"]

    # the preferences in that old record are still honoured, so the purge costs the user nothing
    assert res["out"]["mode"] == "expert"
    assert stored["canvas"]["pan"] == {"x": 5, "y": 6}
    # and the sequence was not loaded into memory either
    assert res["out"]["docs"] == 0
    assert SECRET not in json.dumps(res["store"])


def test_no_panel_writes_a_sequence_to_its_storage_key():
    """Source sweep: every setItem in the UI names an explicit field list, never a whole state object.

    This is the cheap guard that catches a new panel persisting its inputs by habit. The behavioural
    checks above, and the per-panel tests, cover what the code actually writes.
    """
    # protocol.js hands its whole record over on purpose: it deletes the pasted sequence (`src.text`) as it
    # loads and writes the record straight back, so the field cannot exist by the time prSave runs. The
    # sequence itself lives in sessionStorage, which the browser empties when the session ends. That module
    # keeps its own test; this sweep only has to stop a NEW panel from persisting its inputs by habit.
    exempt = {("protocol.js", "PR_KEY")}

    offenders = []
    for path in sorted(STATIC.glob("*.js")):
        for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if "localStorage.setItem" not in line:
                continue
            # Allowed: a built object/field list, or a helper that builds one (prefsOf, out, a literal).
            if "JSON.stringify({" in line or "JSON.stringify(out" in line or "prefsOf(" in line:
                continue
            if any(path.name == f and key in line for f, key in exempt):
                continue
            offenders.append(f"{path.name}:{n}: {line.strip()}")
    assert not offenders, (
        "these writes hand a whole state object to localStorage; persist an explicit field list instead:\n"
        + "\n".join(offenders)
    )
