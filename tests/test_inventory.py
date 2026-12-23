"""P0-2 Laboratuvar Envanteri testleri (engine/rea/inventory.py, server.py API, inventory.js ve statik dosya tamlığı)."""
from __future__ import annotations

import json
import pathlib
import re
import shutil
import subprocess
import threading
import urllib.error
import urllib.request

import pytest

from rea import inventory as inv
from rea.fsutil import ROOT
from rea.state import State

STATIC = ROOT / "applications" / "web" / "static"


def _http(url: str, method: str = "GET", body=None, headers=None):
    hdrs = dict(headers or {})
    data = None
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        hdrs.setdefault("Content-Type", "application/json")
    req = urllib.request.Request(url, data=data, headers=hdrs, method=method)
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            raw = r.read()
            ct = r.headers.get("Content-Type", "")
            return r.status, (json.loads(raw) if "application/json" in ct else raw.decode("utf-8"))
    except urllib.error.HTTPError as e:
        raw = e.read()
        try:
            return e.code, json.loads(raw)
        except ValueError:
            return e.code, raw.decode("utf-8", errors="replace")


# ------------------------------------------------------------------ unit: engine/rea/inventory.py
def test_inventory_save_list_search_filter_and_delete(tmp_path):
    st = State(tmp_path / "state.db")

    plasmid = inv.save_item(st, {
        "name": "pUC19_demo",
        "kind": "plasmid",
        "sequence": ">pUC19\nTCGCGCGTTTCGGTGATGACGGTGAAAACCTCTGACACATGCAGCTCCCGGAGACGGTCACAGCTTGTCTGTA\n",
        "tags": "AmpR, pUC, AmpR",
        "notes": "Standart klonlama vektörü",
    })
    assert plasmid["id"].startswith("inv-")
    assert plasmid["circular"] is True
    assert plasmid["length"] == 73
    assert plasmid["tags"] == ["AmpR", "pUC"]  # deduplicated
    assert plasmid["gc_pct"] is not None and 50 < plasmid["gc_pct"] < 65
    assert plasmid["fasta"].startswith(">pUC19_demo\n")

    primer = inv.save_item(st, {
        "kind": "primer",
        "sequence": ">M13_Forward\ngtaaaacgacggccagt\n",
        "tags": ["sekanslama"],
    })
    assert primer["name"] == "M13_Forward"  # header fallback
    assert primer["circular"] is False
    assert primer["sequence"] == "GTAAAACGACGGCCAGT"

    prot = inv.save_item(st, {
        "name": "Lysozyme_demo",
        "kind": "protein",
        "sequence": "MKALIVLGLVLLSVTVQGKVFERCELARTLKRLGMDGYRGISLANWMCLAKWESGYNTRATNYNAGDRSTDYGIFQINSRYWCNDGKTPGAVNACHLSCSALLQDNIADAVACAKRVVRDPQGIRAWVAWRNRCQNRDVRQYVQGCGV",
        "notes": "İnsan lizozimi",
    })
    assert prot["gc_pct"] is None and prot["circular"] is False

    # List & counts
    all_data = inv.list_all(st)
    assert all_data["counts"]["saved"] == 3
    assert all_data["counts"]["plasmid"] == 1
    assert all_data["counts"]["primer"] == 1
    assert all_data["counts"]["protein"] == 1

    # Search by tag / note / name
    by_tag = inv.list_all(st, q="AmpR")
    assert [x["id"] for x in by_tag["items"]] == [plasmid["id"]]
    by_kind = inv.list_all(st, kind="primer")
    assert [x["id"] for x in by_kind["items"]] == [primer["id"]]

    # Update preserves created timestamp
    updated = inv.save_item(st, {
        "id": plasmid["id"],
        "name": "pUC19_v2",
        "kind": "plasmid",
        "sequence": plasmid["sequence"],
        "notes": "Güncellendi",
    })
    assert updated["created"] == plasmid["created"] and updated["name"] == "pUC19_v2"

    # Full fetch & delete
    got = inv.get_item(st, plasmid["id"])
    assert got["sequence"] == plasmid["sequence"] and got["name"] == "pUC19_v2"
    assert inv.delete_item(st, plasmid["id"]) is True
    with pytest.raises(KeyError):
        inv.get_item(st, plasmid["id"])
    with pytest.raises(KeyError):
        inv.delete_item(st, plasmid["id"])


@pytest.mark.parametrize("payload,needle", [
    ({"name": "bad", "kind": "rna_unknown", "sequence": "ACGT"}, "Geçersiz tür"),
    ({"name": "bad", "kind": "dna", "sequence": ""}, "boş olamaz"),
    ({"name": "bad", "kind": "dna", "sequence": "ACGTXYZ"}, "geçersiz karakter"),
    ({"name": "bad", "kind": "protein", "sequence": "MKVL123!@#"}, "geçersiz karakter"),
    ({"name": "", "kind": "dna", "sequence": "ACGT"}, "Kayıt adı boş olamaz"),
])
def test_inventory_validation_rejects_bad_inputs(tmp_path, payload, needle):
    st = State(tmp_path / "state.db")
    with pytest.raises(ValueError, match=re.escape(needle)):
        inv.save_item(st, payload)


def test_inventory_artifact_path_traversal_is_refused(tmp_path):
    st = State(tmp_path / "state.db")
    # Insert a malicious outside path directly into SQLite artifacts table
    with st.conn() as c:
        c.execute(
            "INSERT INTO artifacts(tool, kind, path, sha256, immutable, note, created) VALUES (?,?,?,?,?,?,?)",
            ("test", "golden_output", "../../etc/passwd.fasta", "0" * 64, 0, "evil", "2026-12-23T00:00:00Z"),
        )
        aid = c.execute("SELECT last_insert_rowid()").fetchone()[0]
    with pytest.raises(KeyError):
        inv.get_artifact_record(st, aid)
    # Also must not appear in list_all artifacts
    assert inv.list_all(st)["artifacts"] == []


# ------------------------------------------------------------------ HTTP API + security + static completeness
@pytest.fixture()
def live_server(tmp_path, monkeypatch):
    import server
    from rea.jobs import JobManager
    st = State(tmp_path / "state.db")
    jm = JobManager(workers=1, state=st, catalog=server.CATALOG)
    monkeypatch.setattr(server, "JOBS", jm)
    srv = server.ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}", st
    srv.shutdown()


def test_every_static_asset_referenced_in_index_html_is_served_200(live_server):
    """Prevents regressions like /static/labcalc.js being omitted from server.STATIC."""
    base, _ = live_server
    import server
    code, html = _http(base + "/")
    assert code == 200
    refs = sorted(set(re.findall(r"""(?:src|href)=["'](/static/[^"']+)["']""", html)))
    assert "/static/labcalc.js" in refs and "/static/inventory.js" in refs and "/static/protocol.js" in refs
    for path in refs:
        assert path in server.STATIC, f"{path} is referenced in index.html but missing from server.STATIC"
        sc, body = _http(base + path)
        assert sc == 200 and len(body) > 50, f"{path} returned {sc}"


def test_inventory_http_crud_and_security_guards(live_server):
    base, _ = live_server
    # Initial empty saved list
    sc, data = _http(base + "/api/inventory")
    assert sc == 200 and data["counts"]["saved"] == 0

    # Create
    sc, created = _http(base + "/api/inventory", "POST", {
        "name": "pTest_01", "kind": "plasmid", "sequence": "ATGCGTACGTAGCTAGCTAG", "tags": ["KanR"],
    })
    assert sc == 201 and created["name"] == "pTest_01" and created["circular"] is True
    iid = created["id"]

    # Fetch detail
    sc, detail = _http(base + f"/api/inventory/{iid}")
    assert sc == 200 and detail["sequence"] == "ATGCGTACGTAGCTAGCTAG" and detail["fasta"].startswith(">pTest_01")

    # Query filter via HTTP
    sc, found = _http(base + "/api/inventory?q=KanR&kind=plasmid")
    assert sc == 200 and [x["id"] for x in found["items"]] == [iid]

    # Security: foreign Origin refused (403)
    sc, _ = _http(base + "/api/inventory", "POST",
                  {"name": "x", "kind": "dna", "sequence": "ACGT"},
                  headers={"Origin": "https://evil.example"})
    assert sc == 403
    sc, _ = _http(base + f"/api/inventory/{iid}/delete", "POST", {},
                  headers={"Origin": "https://evil.example"})
    assert sc == 403

    # Security: non-JSON Content-Type refused (415)
    sc, _ = _http(base + "/api/inventory", "POST",
                  {"name": "x", "kind": "dna", "sequence": "ACGT"},
                  headers={"Content-Type": "text/plain"})
    assert sc == 415

    # Security: foreign Host refused (403)
    sc, _ = _http(base + "/api/inventory", headers={"Host": "evil.example"})
    assert sc == 403

    # Delete succeeds with valid local request
    sc, deleted = _http(base + f"/api/inventory/{iid}/delete", "POST", {})
    assert sc == 200 and deleted["deleted"] is True
    sc, _ = _http(base + f"/api/inventory/{iid}")
    assert sc == 404


# ------------------------------------------------------------------ Node.js UI tests for inventory.js
def test_inventory_ui_privacy_filtering_xss_and_one_click_reopen():
    if shutil.which("node") is None:
        pytest.skip("node not available")
    inv_js = STATIC / "inventory.js"
    text = inv_js.read_text(encoding="utf-8")
    assert "http://" not in text and "https://" not in text
    body = r"""
(async () => {
  INV_PREFS.kind = 'plasmid';
  invSavePrefs();
  const sample = {
    items: [
      {id:'inv-1', name:'<script>x</script>pUC19', kind:'plasmid', length:2686, circular:true, gc_pct:50.6, tags:['<b>AmpR</b>'], notes:'not <img onerror=1>', sha256:'abcdef1234', updated:'2026-12-23', preview:'TCGCGC'},
      {id:'inv-2', name:'M13_Fwd', kind:'primer', length:17, circular:false, gc_pct:52.9, tags:['seq'], notes:'', sha256:'1234567890', updated:'2026-12-23', preview:'GTAAAA'},
    ],
    artifacts: [{id:1, name:'lysozyme', tool:'emboss.pepstats', path:'x.fasta', sha256:'9999', artifact_kind:'golden_output', size_bytes:120}],
    jobs: [{id:'j1', name:'emboss.pepstats · j1', tool:'emboss.pepstats', created:'2026-12-23', runtime_s:0.2, input_files:['sequence.fasta']}],
  };
  const f1 = invFilterRecords(sample, 'AmpR', 'all');
  const f2 = invFilterRecords(sample, '', 'primer');
  const cardHtml = invRenderSavedCard(sample.items[0]);

  await invOpenIn('item', 'inv-1', 'workbench');
  await invOpenIn('item', 'inv-1', 'map');
  await invOpenIn('item', 'inv-1', 'cloning-vector');
  await invOpenIn('item', 'inv-2', 'calc');

  console.log(JSON.stringify({
    stored: lstore['rea-lab-inventory-v1'],
    f1Count: f1.items.length,
    f2Ids: f2.items.map(x=>x.id),
    xssSafe: !cardHtml.includes('<script>') && !cardHtml.includes('<b>AmpR') && !cardHtml.includes('<img') && cardHtml.includes('&lt;script&gt;'),
    openedCount: opened.length,
    clVector: CL.vector,
    lcOligo: LC_STATE.ngpmol.seq,
    lcKind: LC_STATE.ngpmol.kind,
    navs,
  }));
})();
"""
    runner = f"""
const vm=require('vm'),fs=require('fs');
const lstore={{}};
const web=s=>({{getItem:k=>s[k]||null,setItem:(k,v)=>s[k]=String(v),removeItem:k=>{{delete s[k]}}}});
const recMap = {{
  '/api/inventory/inv-1': {{id:'inv-1', name:'pUC19_X', kind:'plasmid', circular:true, length:16, sequence:'ATGCATGCATGCATGC', fasta:'>pUC19_X\\nATGCATGCATGCATGC\\n'}},
  '/api/inventory/inv-2': {{id:'inv-2', name:'M13_Fwd', kind:'primer', circular:false, length:17, sequence:'GTAAAACGACGGCCAGT', fasta:'>M13_Fwd\\nGTAAAACGACGGCCAGT\\n'}},
}};
const ctx = {{
  localStorage: web(lstore), lstore, console,
  opened: [], navs: [], toasts: [],
  S: {{view:'inventory'}},
  CL: {{vector:'', insert:'', vector_circular:false, insert_circular:false}},
  LC_STATE: {{tab:'dilution', ngpmol:{{kind:'dsdna', bp:'3000', seq:''}}}},
  lcSaveTab: ()=>{{}},
  api: async u => recMap[u],
  openFasta: (f,l) => ctx.opened.push({{f,l}}),
  save: ()=>{{}}, render: ()=>{{}}, nav: w => ctx.navs.push(w), toast: m => ctx.toasts.push(m),
  esc: s => String(s==null?'':s).replace(/[&<>"']/g,c=>({{'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}}[c])),
}};
ctx.globalThis = ctx; vm.createContext(ctx);
vm.runInContext(fs.readFileSync({json.dumps(str(inv_js))}, 'utf8'), ctx);
vm.runInContext({json.dumps(body)}, ctx);
"""
    r = subprocess.run(["node", "-e", runner], capture_output=True, text=True, encoding="utf-8")
    assert r.returncode == 0, r.stderr
    out = json.loads(r.stdout)
    assert out["stored"] == '{"kind":"plasmid"}'
    assert "ATGC" not in out["stored"] and "GTAAA" not in out["stored"]
    assert out["f1Count"] == 1 and out["f2Ids"] == ["inv-2"]
    assert out["xssSafe"] is True
    assert out["openedCount"] == 2
    assert out["clVector"].startswith(">pUC19_X")
    assert out["lcKind"] == "oligo" and out["lcOligo"] == "GTAAAACGACGGCCAGT"
    assert "cloning" in out["navs"] and "calc" in out["navs"]
