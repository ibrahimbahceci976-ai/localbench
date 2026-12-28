"""P2 structure metadata (confidence only when declared) and the new HTTP routes (preview, evidence, projects, Mol*)."""
import base64
import json
import pathlib
import threading
import urllib.error
import urllib.request

import pytest

from localbench import formats as F
from localbench import structure as ST
from localbench.backends import emboss as E

FIX = pathlib.Path(__file__).parent / "fixtures"
ROOT = pathlib.Path(__file__).resolve().parents[1]
MOLSTAR = ROOT / "applications" / "web" / "static" / "vendor" / "molstar" / "molstar.js"


def test_pdb_metadata_and_bfactor_never_called_confidence():
    r = F.read_file("x.pdb", (FIX / "synthetic_peptide.pdb").read_bytes())
    s = r["structure"]
    assert s["id"] == "XSYN" and s["method"] == "THEORETICAL MODEL"
    assert s["chains"][0]["sequence"] == "GAS" and s["chains"][0]["source"] == "SEQRES"
    assert s["b_factor"] == {"n": 15, "min": 10.0, "max": 24.0, "mean": 17.0}
    assert s["confidence"] is None
    assert [x["id"] for x in r["records"]] == ["XSYN_A"]


def test_pdb_alphafold_title_is_only_a_hint():
    text = (FIX / "synthetic_peptide.pdb").read_text().replace(
        "SYNTHETIC THREE-RESIDUE TEST PEPTIDE (NOT A REAL STRUCTURE)", "ALPHAFOLD MONOMER V2.0 PREDICTION FOR TEST")
    s = F.read_file("af.pdb", text.encode())["structure"]
    assert s["confidence"] is None
    assert s["hints"] and "B-factors" in s["hints"][0]


def test_modelcif_confidence_is_read_with_its_meaning():
    s = F.read_file("m.cif", (FIX / "synthetic_model.cif").read_bytes())["structure"]
    c = s["confidence"]
    assert c["declared_by"] == "ModelCIF _ma_qa_metric"
    assert c["metrics"][0]["name"] == "pLDDT" and c["metrics"][0]["per_residue"] == {"n": 3, "min": 62.0, "max": 77.0, "mean": 71.5}
    assert c["global"][0]["value"] == "71.50"
    assert "not an experimental B-factor" in c["meaning"]
    assert s["chains"][0]["sequence"] == "GAS"


def test_mmcif_without_qa_metric_has_no_confidence():
    text = (FIX / "synthetic_model.cif").read_text()
    text = "\n".join(l for l in text.splitlines() if "ma_qa_metric" not in l and not l.startswith(("1 pLDDT", "2 pLDDT", "A GLY 1 1", "A ALA 2 1", "A SER 3 1")))
    s = F.read_file("m.cif", text.encode())["structure"]
    assert s["confidence"] is None and s["chains"][0]["sequence"] == "GAS"


def test_cif_tokenizer_quotes_and_text_fields():
    c = ST.parse_cif("data_x\n_struct.title\n;multi\nline\n;\n_entry.id 'a b'\nloop_\n_t.a\n_t.b\n1 'x y'\n2 \"z\"\n")
    assert c["struct"]["title"] == ["multi\nline"] and c["entry"]["id"] == ["a b"] and c["t"]["b"] == ["x y", "z"]


# ---------------------------------------------------------------- HTTP
@pytest.fixture(scope="module")
def base():
    import server
    srv = server.ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}"
    srv.shutdown()


def post(base, path, body):
    req = urllib.request.Request(base + path, json.dumps(body).encode(), {"Content-Type": "application/json"})
    with urllib.request.urlopen(req) as r:
        return r.status, json.loads(r.read())


def test_preview_route_unicode_filename(base):
    name = "örnek_İğüşçö_ı.fasta"
    s, p = post(base, "/api/files/preview", {"name": name, "data_b64": base64.b64encode(b">x\nACGT\n").decode()})
    assert s == 200 and p["file"]["name"] == name and p["records"][0]["sequence"] == "ACGT"


def test_preview_route_rejects_bad_base64(base):
    with pytest.raises(urllib.error.HTTPError) as e:
        post(base, "/api/files/preview", {"name": "x", "data_b64": "@@notbase64"})
    assert e.value.code == 400


def test_opencloning_routes_roundtrip(base):
    from test_evidence_project import project_with_protein_and_dna
    p = project_with_protein_and_dna()
    _, v = post(base, "/api/projects/validate", {"project": p})
    assert v == p
    _, ex = post(base, "/api/opencloning/export", {"project": p})
    _, im = post(base, "/api/opencloning/import", {"data": ex["opencloning"]})
    assert im["project"]["entities"][0]["sequence"] == p["entities"][0]["sequence"]


def test_molstar_route_only_serves_whitelisted_local_build(base):
    for bad in ("/static/vendor/molstar/../../app.js", "/static/vendor/molstar/index.html"):
        with pytest.raises(urllib.error.HTTPError) as e:
            urllib.request.urlopen(base + bad)
        assert e.value.code == 404
    if MOLSTAR.exists():
        with urllib.request.urlopen(base + "/static/vendor/molstar/molstar.js") as r:
            assert r.status == 200 and "javascript" in r.headers["Content-Type"]
    else:
        with pytest.raises(urllib.error.HTTPError) as e:
            urllib.request.urlopen(base + "/static/vendor/molstar/molstar.js")
        assert e.value.code == 404


def test_index_loads_labkit_after_app(base):
    with urllib.request.urlopen(base + "/") as r:
        html = r.read().decode()
    assert html.index("/static/app.js") < html.index("/static/labkit.js")
    with urllib.request.urlopen(base + "/static/labkit.js") as r:
        js = r.read().decode()
    assert "molstar.js" in js and "https://" not in js.split("*/", 1)[1]        # no remote URLs in the page code


@pytest.mark.skipif(not E.available("pepstats"), reason="EMBOSS binaries not built")
def test_job_payload_and_evidence_route(base):
    _, job = post(base, "/api/jobs", {"tool": "emboss.pepstats", "inputs": {"sequence": ">p\nMKVLAAGIWKKLLAAVVIIEEQQ\n"}})
    import server
    server.JOBS.wait(job["id"])
    with urllib.request.urlopen(f"{base}/api/jobs/{job['id']}") as r:
        payload = json.loads(r.read())
    with urllib.request.urlopen(f"{base}/api/jobs/{job['id']}/evidence") as r:
        ev = json.loads(r.read())
        assert "attachment" in r.headers["Content-Disposition"]
    assert payload["evidence"]["evidence_id"] == ev["evidence_id"]
    assert payload["results"][0]["molecular_weight"] > 0                       # science unchanged by evidence layer
