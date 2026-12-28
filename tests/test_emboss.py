"""Reference-backend regression tests: golden outputs, parsers, mode equivalence, exports, HTTP API."""
import json
import pathlib
import threading
import urllib.error
import urllib.request

import pytest

from localbench import parsers
from localbench.backends import emboss as E
from localbench.fsutil import ROOT
from localbench.jobs import JobManager

GOLD = ROOT / "references" / "golden" / "emboss"
JSON = {"Content-Type": "application/json"}   # the server refuses any other type on a state-changing request
pytestmark = pytest.mark.skipif(not E.available("pepstats"), reason="EMBOSS reference binaries not built")
CASES = sorted(GOLD.glob("*/*/manifest.json"))


@pytest.fixture(scope="module")
def jm():
    return JobManager(workers=2)


def _inputs(case_dir: pathlib.Path):
    return {f.stem: f.read_text() for f in case_dir.glob("*.fasta")}


@pytest.mark.parametrize("manifest", CASES, ids=lambda p: f"{p.parent.parent.name}-{p.parent.name}")
def test_golden_regression(jm, manifest):
    m = json.loads(manifest.read_text())
    job = jm.wait(jm.submit(m["tool"], m["params"], _inputs(manifest.parent))["id"])
    assert job["status"] == "done", job.get("error")
    assert job["config"]["config_hash"] == m["config"]["config_hash"]
    for name in m["outputs"]:
        got = (ROOT / job["out_dir"] / name).read_text(encoding="latin-1")
        exp = (manifest.parent / name).read_text(encoding="latin-1")
        assert parsers.normalise(got) == parsers.normalise(exp), name


def test_golden_set_size():
    assert len(CASES) >= 23


def test_known_reference_values():
    u = parsers.pepstats((GOLD / "pepstats/ubiquitin_default/outfile.pepstats").read_text())[0]
    assert u["molecular_weight"] == 8564.84 and u["residues"] == 76      # ExPASy ProtParam: 8564.84 Da
    a = parsers.alignment((GOLD / "needle/lysozymes_default/outfile.needle").read_text())[0]
    assert (a["identity"], a["length"], a["score"]) == (84, 148, 476.0)
    assert parsers.iep((GOLD / "iep/lysozyme_default/outfile.iep").read_text())[0]["isoelectric_point"] == 9.3229


def test_guided_and_expert_are_identical(jm):
    import exports
    seq = (GOLD / "pepstats/lysozyme_default/sequence.fasta").read_text()
    a = jm.wait(jm.submit("emboss.pepstats", {"termini": True}, {"sequence": seq}, "guided")["id"])
    b = jm.wait(jm.submit("emboss.pepstats", {"termini": "Y"}, {"sequence": seq}, "expert")["id"])
    assert a["config"]["config_hash"] == b["config"]["config_hash"]
    for fmt in ("json", "csv", "html"):
        assert exports.EXPORTERS[fmt][1](a) == exports.EXPORTERS[fmt][1](b)
    assert exports.to_zip(a) == exports.to_zip(b)


def test_alignment_exports_identical_despite_rundate(jm):
    import exports
    h = (GOLD / "needle/lysozymes_default/asequence.fasta").read_text()
    c = (GOLD / "needle/lysozymes_default/bsequence.fasta").read_text()
    a = jm.wait(jm.submit("emboss.needle", {}, {"asequence": h, "bsequence": c}, "guided")["id"])
    b = jm.wait(jm.submit("emboss.needle", {}, {"asequence": h, "bsequence": c}, "expert")["id"])
    assert exports.to_zip(a) == exports.to_zip(b)


def test_validation_rejects_bad_input(jm):
    with pytest.raises(ValueError):
        jm.submit("emboss.pepstats", {}, {"sequence": ">x\nACDE1@@"})
    with pytest.raises(ValueError):
        jm.submit("emboss.needle", {"gapopen": 500}, {"asequence": ">a\nACD", "bsequence": ">b\nACD"})
    with pytest.raises(ValueError):
        jm.submit("emboss.pepstats", {"nosuch": 1}, {"sequence": ">x\nACDE"})
    with pytest.raises(ValueError):
        jm.submit("emboss.needle", {"datafile": "../../secret"}, {"asequence": ">a\nACD", "bsequence": ">b\nACD"})


def test_alignment_memory_guard(jm):
    big = ">a\n" + "ACDEFGHIKL" * 700 + "\n"     # 7000 x 7000 = 49e6 cells > 40e6 limit (~600 MB)
    with pytest.raises(ValueError, match="too large"):
        jm.submit("emboss.needle", {}, {"asequence": big, "bsequence": big.replace(">a", ">b")})


def test_timeout_is_enforced(jm):
    spec = jm.catalog.get("emboss.pepstats")
    old = spec.resources["timeout_s"]
    spec.resources["timeout_s"] = 0.000001
    try:
        job = jm.wait(jm.submit("emboss.pepstats", {}, {"sequence": ">x\nACDEFGHIK"})["id"])
        assert job["status"] == "failed" and "timeout" in job["error"]
    finally:
        spec.resources["timeout_s"] = old


def test_http_api_round_trip():
    import server
    srv = server.ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    try:
        tools = json.loads(urllib.request.urlopen(base + "/api/tools").read())
        assert {t["name"] for t in tools} == {"pepstats", "iep", "pepinfo", "needle", "water"}
        ex = json.loads(urllib.request.urlopen(base + "/api/examples").read())
        req = urllib.request.Request(base + "/api/jobs", data=json.dumps(
            {"tool": "emboss.water", "inputs": ex["lysozyme_pair"]["inputs"], "mode": "guided"}).encode(),
            headers=JSON)
        job = json.loads(urllib.request.urlopen(req).read())
        server.JOBS.wait(job["id"])
        full = json.loads(urllib.request.urlopen(f"{base}/api/jobs/{job['id']}").read())
        assert full["results"][0]["score"] == 477.0
        csv = urllib.request.urlopen(f"{base}/api/jobs/{job['id']}/export/csv").read().decode()
        assert "LYSC_HUMAN,LYSC_CHICK,EBLOSUM62" in csv
        bad = urllib.request.Request(base + "/api/jobs", data=json.dumps({"tool": "emboss.iep", "inputs": {}}).encode(),
                                     headers=JSON)
        with pytest.raises(urllib.error.HTTPError) as e:
            urllib.request.urlopen(bad)
        assert e.value.code == 400
    finally:
        srv.shutdown()
