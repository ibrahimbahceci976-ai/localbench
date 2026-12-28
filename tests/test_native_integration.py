"""Native tools through the shared infrastructure: registry, catalogue, job engine, resource gate, exports,
evidence, HTTP API. EMBOSS behaviour must stay unchanged."""
import inspect
import json
import threading
import time
import urllib.error
import urllib.request

import pytest

from localbench import evidence
from localbench.jobs import JobManager
from localbench.native import examples_data, registry
from localbench.native.base import RESULT_SCHEMA, NativeTool, ToolError
from localbench.registry.catalog import Catalog
from localbench.registry.schema import INPUT_TYPES
from localbench.scheduler import ResourceExhausted, ResourceGate
from localbench.state import State

EX = examples_data.structure_examples()


@pytest.fixture
def jm(tmp_path):
    m = JobManager(workers=2, state=State(tmp_path / "state.db"))
    yield m
    m.pool.shutdown(wait=True)


# ---------------------------------------------------------------- registry / catalogue
def test_registry_and_catalogue():
    assert registry.ids() == ["native.accession", "native.assembly", "native.blast", "native.codon",
                              "native.conservation", "native.ligation", "native.msa", "native.mutagenesis",
                              "native.orf", "native.pcr", "native.primer", "native.primerqc",
                              "native.restriction", "native.sanger", "native.superpose"]
    c = Catalog()
    assert [s.id for s in c.all()] == ["emboss.pepstats", "emboss.iep", "emboss.pepinfo", "emboss.needle",
                                       "emboss.water"]           # EMBOSS list (current UI) unchanged
    assert [s.id for s in c.native()] == registry.ids()
    assert c.get("native.superpose").backend == "python:localbench.native.superpose"
    d = registry.describe("native.conservation")
    assert d["validation"]["oracle"].startswith("Jalview") and d["references"] and d["interface"]["inputs"] == ["alignment"]
    with pytest.raises(KeyError):
        registry.get("native.nope")


def test_every_native_tool_follows_the_contract():
    for tid in registry.ids():
        t = registry.get(tid)
        s = t.spec
        assert s.id == tid and s.backend.startswith("python:") and s.version and s.purpose
        assert t.method and t.references and t.validation.get("golden")
        assert any(p.type in INPUT_TYPES for p in s.params)
        for p in s.params:
            assert p.label, f"{tid}.{p.name} needs a label for the UI"
            if p.type == "choice":
                assert p.default in [c[0] for c in p.choices]
        # The job runner calls these by position; a drifted signature would leave every job of that tool
        # queued for ever (the worker thread dies on a TypeError nobody sees).
        for name in ("prepare", "run", "evidence_results", "table", "estimate_mem_mb"):
            got = list(inspect.signature(getattr(t, name)).parameters)
            want = [p for p in inspect.signature(getattr(NativeTool, name)).parameters if p != "self"]
            assert got == want, f"{tid}.{name}({', '.join(got)}) must take ({', '.join(want)})"


# ---------------------------------------------------------------- job engine
def _wait(jm, job):
    return jm.wait(job["id"], timeout=60)


def test_superpose_job_end_to_end(jm):
    job = jm.submit("native.superpose", {"cycles": 5}, {"mobile": EX["helix_b"], "target": EX["helix_a"]})
    assert job["input_files"] == {"mobile": "mobile.pdb", "target": "target.pdb"}
    done = _wait(jm, job)
    assert done["status"] == "done", done.get("error")
    assert done["outputs"] == ["result.json", "mobile_superposed.pdb"]
    env = json.loads(jm.output_path(done["id"], "result.json").read_text(encoding="utf-8"))
    assert env["schema"] == RESULT_SCHEMA and env["tool"] == "native.superpose"
    assert env["params"]["atoms"] == "CA" and env["params"]["cutoff"] == 2.0   # defaults filled -> in config hash
    assert env["result"]["n_pairs"] == 30 and env["result"]["rmsd"] > 0


def test_identical_configuration_gives_identical_result_and_hash(jm):
    a = jm.submit("native.conservation", {}, {"alignment": examples_data.ALIGNMENT})
    b = jm.submit("native.conservation", {"max_gap_pct": 25}, {"alignment": examples_data.ALIGNMENT}, mode="guided")
    a, b = _wait(jm, a), _wait(jm, b)
    assert a["config"]["config_hash"] == b["config"]["config_hash"]
    ra = jm.output_path(a["id"], "result.json").read_bytes()
    assert ra == jm.output_path(b["id"], "result.json").read_bytes()


def test_typed_errors_at_submit_and_at_run(jm):
    with pytest.raises(ToolError) as e:
        jm.submit("native.conservation", {}, {"alignment": ">a\nMK#\n"})
    assert e.value.code == "invalid_input" and e.value.field == "alignment"
    with pytest.raises(ValueError):
        jm.submit("native.superpose", {"cutoff": -1}, {"mobile": EX["helix_a"], "target": EX["helix_a"]})
    with pytest.raises(ToolError):
        jm.submit("native.superpose", {}, {"mobile": EX["helix_a"], "target": EX["helix_a"], "extra": "x"})
    # valid files but nothing to pair -> fails at run time with a typed error in the job record
    job = jm.submit("native.superpose", {"mobile_chain": "Z"}, {"mobile": EX["helix_a"], "target": EX["helix_a"]})
    done = _wait(jm, job)
    assert done["status"] == "failed" and done["error_detail"]["code"] == "invalid_input"
    assert done["error_detail"]["field"] == "mobile_chain"


def test_emboss_spec_still_rejects_native_param_types(jm):
    with pytest.raises(ValueError):
        jm.configure("emboss.pepstats", {"bogus": 1}, {"sequence": "MKV"})


# ---------------------------------------------------------------- resource gate
def test_gate_rejects_impossible_jobs_and_limits_concurrency():
    g = ResourceGate(cpu_slots=1, budget_mb=100, probe=lambda: 10_000)
    with pytest.raises(ResourceExhausted):
        g.acquire(500)
    g.acquire(60)
    with pytest.raises(ResourceExhausted):
        g.acquire(10, timeout=0.2)                 # CPU slot taken
    g.release(60)
    g.acquire(10, timeout=0.2)
    g.release(10)
    assert g.status()["running"] == 0 and g.status()["reserved_mb"] == 0


def test_gate_waits_for_memory_then_proceeds():
    g = ResourceGate(cpu_slots=4, budget_mb=100, probe=lambda: None)
    g.acquire(80)
    started = []
    t = threading.Thread(target=lambda: (g.acquire(50, timeout=5), started.append(time.monotonic())))
    t0 = time.monotonic()
    t.start()
    time.sleep(0.3)
    assert not started
    g.release(80)
    t.join(5)
    assert started and started[0] - t0 >= 0.25
    g.release(50)


def test_gate_respects_low_free_memory_unless_idle():
    g = ResourceGate(cpu_slots=4, reserve_mb=500, budget_mb=10_000, probe=lambda: 600)
    g.acquire(200)                                 # idle machine: first job always admitted
    with pytest.raises(ResourceExhausted):
        g.acquire(200, timeout=0.2)                # 600 - 200 < reserve while another job runs
    g.release(200)


def test_failed_admission_is_reported_in_job(tmp_path):
    m = JobManager(workers=1, state=State(tmp_path / "s.db"), gate=ResourceGate(cpu_slots=1, budget_mb=1))
    job = m.submit("native.conservation", {}, {"alignment": examples_data.ALIGNMENT})
    done = m.wait(job["id"], 30)
    m.pool.shutdown(wait=True)
    assert done["status"] == "failed" and done["error_detail"]["code"] == "resource"


# ---------------------------------------------------------------- exports + evidence + HTTP
@pytest.fixture(scope="module")
def base():
    import server
    srv = server.ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}"
    srv.shutdown()


def _post(base, path, body):
    req = urllib.request.Request(base + path, json.dumps(body).encode(), {"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read())


def _get(base, path, raw=False):
    with urllib.request.urlopen(base + path) as r:
        data = r.read()
        return data if raw else json.loads(data)


def test_http_native_tools_examples_and_resources(base):
    tools = _get(base, "/api/tools/native")
    assert [t["id"] for t in tools] == ["native.accession", "native.assembly", "native.blast",
                                        "native.codon", "native.conservation", "native.ligation",
                                        "native.msa", "native.mutagenesis", "native.orf", "native.pcr",
                                        "native.primer", "native.primerqc", "native.restriction",
                                        "native.sanger", "native.superpose"]
    assert all({"params", "method", "references", "validation", "interface"} <= set(t) for t in tools)
    ex = _get(base, "/api/native/examples")
    assert set(ex) == {"native.superpose", "native.conservation", "native.restriction", "native.orf",
                       "native.primer", "native.primerqc", "native.ligation", "native.codon",
                       "native.mutagenesis", "native.sanger", "native.pcr", "native.assembly", "native.msa",
                       "native.blast", "native.accession"}
    enz = _get(base, "/api/native/enzymes")
    assert len(enz["enzymes"]) == 78 and enz["max_per_digest"] == 20
    eco = next(e for e in enz["enzymes"] if e["name"] == "EcoRI")
    assert eco["site"] == "GAATTC" and eco["end"] == "5' overhang" and eco["palindromic"] is True
    assert {"cpu_slots", "budget_mb"} <= set(_get(base, "/api/resources"))
    assert [t["id"] for t in _get(base, "/api/tools")][0] == "emboss.pepstats"    # EMBOSS listing unchanged


def test_http_superpose_job_exports_and_crosschecked_evidence(base):
    import server
    ex = _get(base, "/api/native/examples")["native.superpose"]["dimer"]
    code, job = _post(base, "/api/jobs", {"tool": "native.superpose", "inputs": ex["inputs"], "params": ex["params"]})
    assert code == 201
    server.JOBS.wait(job["id"])
    p = _get(base, f"/api/jobs/{job['id']}")
    assert p["status"] == "done" and p["results"]["n_pairs"] == 20
    ev = p["evidence"]
    evidence.validate(ev)
    assert ev["verification"]["status"] == "cross-checked"                   # Biopython SVD agrees
    assert ev["verification"]["checks"][0]["reference"].startswith("Biopython")
    j1 = _get(base, f"/api/jobs/{job['id']}/export/json", raw=True)
    csv = _get(base, f"/api/jobs/{job['id']}/export/csv", raw=True).decode()
    assert csv.splitlines()[1] == "mobile_atom,target_atom,distance_A,kept"
    z = _get(base, f"/api/jobs/{job['id']}/export/zip", raw=True)
    code, job2 = _post(base, "/api/jobs", {"tool": "native.superpose", "inputs": ex["inputs"], "params": ex["params"],
                                           "mode": "guided"})
    server.JOBS.wait(job2["id"])
    assert _get(base, f"/api/jobs/{job2['id']}/export/json", raw=True) == j1
    assert _get(base, f"/api/jobs/{job2['id']}/export/zip", raw=True) == z


def test_http_conservation_job_and_typed_error(base):
    import server
    code, job = _post(base, "/api/jobs", {"tool": "native.conservation",
                                          "inputs": {"alignment": examples_data.ALIGNMENT}})
    assert code == 201
    server.JOBS.wait(job["id"])
    p = _get(base, f"/api/jobs/{job['id']}")
    assert p["results"]["symbols"] and p["evidence"]["verification"]["status"] == "reference-only"
    code, err = _post(base, "/api/jobs", {"tool": "native.conservation", "inputs": {"alignment": "not fasta"}})
    assert code == 400 and err["code"] == "invalid_input" and err["field"] == "alignment"


def test_http_restriction_job_gel_and_exports(base):
    import server
    ex = _get(base, "/api/native/examples")["native.restriction"]["plasmid"]
    code, job = _post(base, "/api/jobs", {"tool": "native.restriction", "inputs": ex["inputs"],
                                          "params": ex["params"]})
    assert code == 201
    server.JOBS.wait(job["id"])
    p = _get(base, f"/api/jobs/{job['id']}")
    assert p["status"] == "done", p.get("error")
    r = p["results"]
    assert r["length"] == 3000 and r["circular"] is True
    assert r["cuts"] == [158, 402, 1202, 1602, 1870, 2102, 2200, 2421, 2729]
    assert r["n_cuts"] == 9 and r["n_fragments"] == 9                # circular: cuts == fragments
    assert r["fragment_sizes"] == [800, 429, 400, 308, 268, 244, 232, 221, 98]
    assert sum(r["fragment_sizes"]) == 3000                          # nothing lost, nothing double counted
    assert {e["enzyme"]: e["cuts"] for e in r["per_enzyme"]} == {"EcoRI": 4, "HindIII": 2, "BamHI": 3}
    bands = r["gel"]["bands"]
    assert [b["label"] for b in bands] == ["800", "429", "400", "308", "268", "244", "232", "221", "98"]
    assert bands[0]["rf"] < bands[-1]["rf"]                           # the long fragment runs the shortest way
    assert bands[0]["intensity"] == 1.0 and r["gel"]["hidden_fragments"] == []
    assert p["evidence"]["verification"]["status"] == "reference-only"
    csv = _get(base, f"/api/jobs/{job['id']}/export/csv", raw=True).decode()
    assert csv.splitlines()[1].startswith("fragment,start,end,length_bp,form")
    code, err = _post(base, "/api/jobs", {"tool": "native.restriction", "inputs": ex["inputs"],
                                          "params": {"enzymes": "NoSuchI"}})
    assert code == 400 and err["code"] == "invalid_parameter" and err["field"] == "enzymes"


def test_http_ligation_job_products_file_and_pydna_crosscheck(base):
    """The cloning example end to end: job, product FASTA, CSV export and the pydna runtime cross-check."""
    import server
    ex = _get(base, "/api/native/examples")["native.ligation"]["directional"]
    code, job = _post(base, "/api/jobs", {"tool": "native.ligation", "inputs": ex["inputs"],
                                          "params": ex["params"]})
    assert code == 201
    server.JOBS.wait(job["id"])
    p = _get(base, f"/api/jobs/{job['id']}")
    assert p["status"] == "done", p.get("error")
    r = p["results"]
    assert r["n_products"] == 2 and r["recommended"] == "P1"
    assert r["products"][0]["length"] == 3024 and r["products"][0]["directional"] is True
    assert r["regenerated_enzymes"] == ["EcoRI", "HindIII"]
    assert any(k["kind"] == "vector reassembly" for k in r["risks"])
    fasta = _get(base, f"/api/jobs/{job['id']}/file/products.fasta", raw=True).decode()
    assert fasta.count(">") == 2 and "3024 bp circular" in fasta
    csv = _get(base, f"/api/jobs/{job['id']}/export/csv", raw=True).decode()
    assert csv.splitlines()[1].startswith("product,length_bp,backbone")
    ev = p["evidence"]
    evidence.validate(ev)
    status = ev["verification"]["status"]
    if status == "cross-checked":                                   # pydna installed: every product must agree
        checks = ev["verification"]["checks"]
        assert checks and all(c["agree"] for c in checks)
        assert checks[0]["reference"].startswith("pydna")
    else:                                                           # pydna absent on this machine
        assert status == "reference-only"
    code, err = _post(base, "/api/jobs", {"tool": "native.ligation", "inputs": ex["inputs"],
                                          "params": {"enzymes": "NoSuchI"}})
    assert code == 400 and err["code"] == "invalid_parameter" and err["field"] == "enzymes"


# ---------------------------------------------------------------- UI integration support (2026-12-06)
def test_param_out_of_range_is_a_typed_error_naming_the_field(jm):
    with pytest.raises(ToolError) as e:
        jm.submit("native.superpose", {"cutoff": 500}, {"mobile": EX["helix_a"], "target": EX["helix_a"]})
    assert e.value.code == "invalid_parameter" and e.value.field == "cutoff"
    with pytest.raises(ToolError) as e:
        jm.submit("native.conservation", {"max_gap_pct": "x"}, {"alignment": examples_data.ALIGNMENT})
    assert e.value.code == "invalid_parameter" and e.value.field == "max_gap_pct"


def test_warnings_from_prepare_and_run_are_not_duplicated(jm):
    job = jm.submit("native.conservation", {}, {"alignment": ">a\nMKV-LB\n>b\nMKVALX\n>c\nMRV-L\n"})
    done = _wait(jm, job)
    assert done["status"] == "done" and len(done["warnings"]) == 2 == len(set(done["warnings"]))


def test_http_job_file_route_serves_only_recorded_files(base):
    import server
    ex = _get(base, "/api/native/examples")["native.superpose"]["helix"]
    code, job = _post(base, "/api/jobs", {"tool": "native.superpose", "inputs": ex["inputs"]})
    server.JOBS.wait(job["id"])
    p = _get(base, f"/api/jobs/{job['id']}")
    pdb = _get(base, f"/api/jobs/{job['id']}/file/mobile_superposed.pdb", raw=True).decode()
    assert pdb == p["raw_outputs"]["mobile_superposed.pdb"] and "ATOM  " in pdb
    assert _get(base, f"/api/jobs/{job['id']}/file/{p['input_files']['target']}", raw=True).decode() == ex["inputs"]["target"]
    for bad in ("job.json", "stderr.txt", "..%2Fjob.json", "result.json.bak"):
        with pytest.raises(urllib.error.HTTPError) as e:
            urllib.request.urlopen(f"{base}/api/jobs/{job['id']}/file/{bad}")
        assert e.value.code == 404
    code, err = _post(base, "/api/jobs", {"tool": "native.superpose", "inputs": ex["inputs"], "params": {"cutoff": 500}})
    assert code == 400 and err == {"error": "cutoff: must be <= 100.0", "code": "invalid_parameter", "field": "cutoff"}
