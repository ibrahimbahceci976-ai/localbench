"""P1 — evidence schema, project record, OpenCloning adapter; end-to-end evidence for one protein and one DNA tool."""
import copy
import json
import os
import pathlib
import subprocess

import pytest

from localbench import crosscheck, evidence as ev, formats as F, project as P
from localbench.adapters import opencloning as OC
from localbench.backends import emboss as E
from localbench.fsutil import ROOT
from localbench.jobs import JobManager

import exports

FIX = pathlib.Path(__file__).parent / "fixtures"
LYS = (ROOT / "validation" / "emboss" / "inputs" / "lysozyme_human.fasta").read_text()
CHK = (ROOT / "validation" / "emboss" / "inputs" / "lysozyme_chicken.fasta").read_text()
DNA = "ATGGCTAGCAAAGGAGAAGAACTTTTCACTGGAGTTGTCCCAATTCTTGTTGAATTAGATGGTGATGTTAATGGGCACAAATTTTCTGTC"
needs_emboss = pytest.mark.skipif(not (E.available("pepstats") and E.available("needle")), reason="EMBOSS binaries not built")
try:
    import Bio  # noqa: F401
    HAS_BIO = True
except ImportError:
    HAS_BIO = False


# ---------------------------------------------------------------- evidence schema rules
def _rec(**kw):
    base = dict(tool={"id": "x.y", "version": "1", "engine": "test"}, inputs={"a": {"sha256": "0" * 64}},
                parameters={}, results=[{"name": "mw", "value": 1.0, "unit": "Da"}])
    base.update(kw)
    return ev.make(**base)


def test_evidence_id_is_deterministic_and_content_based():
    a, b = _rec(), _rec(provenance={"created": "later"})
    assert a["evidence_id"] == b["evidence_id"]
    assert _rec(parameters={"w": 9})["evidence_id"] != a["evidence_id"]


def test_cannot_claim_verification_without_executed_checks():
    # Wording changed on 26 Dec 2026 ("...requires at least one executed check"); the guarantee is the same
    # and both cases below still raise. A list mixing executed and not-run checks is valid and is covered in
    # tests/test_evidence_mixed_checks.py -- validate() reads the executed subset, as the schema says.
    with pytest.raises(ValueError, match="at least one executed check"):
        _rec(verification={"status": "cross-checked", "checks": []})
    with pytest.raises(ValueError, match="at least one executed check"):
        _rec(verification={"status": "cross-checked", "checks": [{"executed": False, "agree": None}]})
    with pytest.raises(ValueError, match="agree"):
        _rec(verification={"status": "cross-checked", "checks": [{"executed": True, "agree": False}]})
    with pytest.raises(ValueError, match="unit"):
        _rec(results=[{"name": "mw", "value": 1}])
    assert _rec()["verification"]["status"] == "not-run"


def test_schema_file_matches_python_required_fields():
    schema = json.loads((ROOT / "engine" / "localbench" / "schemas" / "evidence-1.0.schema.json").read_text(encoding="utf-8"))
    assert set(schema["required"]) == set(ev.REQUIRED)
    assert schema["properties"]["verification"]["properties"]["status"]["enum"] == list(ev.STATUSES)


# ---------------------------------------------------------------- project record
def project_with_protein_and_dna():
    p = P.new("test")
    gb = F.read_file("p.gb", (FIX / "ptest_synthetic.gb").read_bytes())
    P.add_entity(p, P.entity_from_record(gb["records"][0], {"file_name": "p.gb", "sha256": gb["file"]["sha256"]}))
    pr = F.read_file("lys.fa", LYS.encode())["records"][0]
    pr["annotations"] = {"note": "ünicode ✓", "nested": {"pI": 9.28, "list": [1, 2.5, None]}}
    P.add_entity(p, P.entity_from_record(pr))
    p["extensions"]["someone.else"] = {"keep": [1, {"x": "y"}]}
    return p


def test_project_roundtrip_is_lossless_including_protein():
    p = project_with_protein_and_dna()
    q = P.loads(P.dumps(p))
    assert q == p
    prot = next(e for e in q["entities"] if e["kind"] == "protein")
    assert prot["sequence"] == F.read_file("lys.fa", LYS.encode())["records"][0]["sequence"]
    assert prot["annotations"]["nested"]["list"] == [1, 2.5, None]


def test_project_validation_rejects_unknown_and_dangling():
    p = project_with_protein_and_dna()
    bad = copy.deepcopy(p)
    bad["surprise"] = 1
    with pytest.raises(ValueError, match="extensions"):
        P.dumps(bad)
    bad = copy.deepcopy(p)
    bad["links"].append({"from": "nope", "to": p["entities"][0]["id"], "relation": "derived_from"})
    with pytest.raises(ValueError, match="does not exist"):
        P.dumps(bad)
    bad = copy.deepcopy(p)
    bad["entities"][0]["kind"] = "plasmid"
    with pytest.raises(ValueError, match="kind"):
        P.dumps(bad)


# ---------------------------------------------------------------- OpenCloning adapter
def test_opencloning_export_import_fixed_point_and_scoped_losses():
    p = project_with_protein_and_dna()
    oc, rep = OC.export(p)
    assert set(oc) == {"sequences", "sources", "primers", "description", "files", "schema_version",
                       "backend_version", "frontend_version"}
    assert [s["type"] for s in oc["sequences"]] == ["TextFileSequence"]
    assert oc["sources"][0]["id"] == oc["sequences"][0]["id"]               # OpenCloning ≥0.4 output rule
    assert any("protein" in x for x in rep["lost"])
    q, _ = OC.import_(json.dumps(oc))
    dna_a = next(e for e in p["entities"] if e["kind"] == "dna")
    dna_b = q["entities"][0]
    for k in ("sequence", "features", "circular", "description"):
        assert dna_a[k] == dna_b[k], k
    assert OC.export(q)[0] == oc                                               # fixed point


def test_opencloning_unknown_parts_kept_verbatim():
    gb = (FIX / "ptest_synthetic.gb").read_text()
    data = {"sequences": [{"id": 1, "type": "TextFileSequence", "sequence_file_format": "genbank",
                           "overhang_crick_3prime": 0, "overhang_watson_3prime": 0, "file_content": gb},
                          {"id": 3, "type": "TemplateSequence", "circular": False, "primer_design": "gateway_bp"},
                          {"id": 2, "type": "ManuallyTypedSequence", "sequence": "acgtacgtacgt", "circular": True,
                           "overhang_crick_3prime": 0, "overhang_watson_3prime": 0}],
            "sources": [{"id": 1, "type": "UploadedFileSource", "output_name": None, "database_id": None, "input": [],
                         "sequence_file_format": "genbank", "file_name": "p.gb", "index_in_file": 0,
                         "circularize": False, "coordinates": None},
                        {"id": 2, "type": "ManuallyTypedSource", "output_name": "typed", "database_id": None,
                         "input": [{"type": "SourceInput", "sequence": 1}]},
                        {"id": 3, "type": "PCRSource", "input": [{"type": "SourceInput", "sequence": 1}]}],
            "primers": [{"id": 9, "type": "Primer", "name": "fwd", "database_id": None, "sequence": "acgt"}],
            "description": "fixture", "files": None, "schema_version": "2.0.1",
            "backend_version": None, "frontend_version": None}
    p, rep = OC.import_(data)
    assert [e["name"] for e in p["entities"]] == ["pTEST", "typed"]
    assert {"from": p["entities"][1]["id"], "to": p["entities"][0]["id"], "relation": "derived_from"} in p["links"]
    out, _ = OC.export(p)
    assert next(s for s in out["sequences"] if s["id"] == 3) == data["sequences"][1]       # TemplateSequence verbatim
    assert {s["id"]: s for s in out["sources"]} == {s["id"]: s for s in data["sources"]}   # history verbatim
    assert out["primers"] == data["primers"]
    assert any("TemplateSequence" in x for x in rep["unsupported"])


# the official OpenCloning model: REA_OC_PYTHON, or the separate venv from requirements-opencloning.txt
_OC_DEFAULT = ROOT / ".venv-oc" / "Scripts" / "python.exe"
OC_PYTHON = os.environ.get("REA_OC_PYTHON") or (str(_OC_DEFAULT) if _OC_DEFAULT.is_file() else "")


@pytest.mark.skipif(not OC_PYTHON, reason="install .venv-oc (requirements-opencloning.txt) or set REA_OC_PYTHON")
def test_export_validates_against_official_opencloning_model(tmp_path):
    oc, _ = OC.export(project_with_protein_and_dna())
    f = tmp_path / "oc.json"
    f.write_text(json.dumps(oc), encoding="utf-8")
    code = ("import json,sys;from opencloning_linkml.datamodel import CloningStrategy;"
            "CloningStrategy.model_validate(json.load(open(sys.argv[1],encoding='utf-8')));print('ok')")
    r = subprocess.run([OC_PYTHON, "-c", code, str(f)], capture_output=True, text=True)
    assert r.stdout.strip() == "ok", r.stderr


# ---------------------------------------------------------------- end to end: protein + DNA tool → evidence
@pytest.fixture(scope="module")
def jm():
    return JobManager(workers=1)


def _run(jm, tool, inputs):
    j = jm.wait(jm.submit(tool, {}, inputs)["id"])
    payload = exports.scientific_payload(j)
    texts = {n: (ROOT / j["out_dir"] / f"{n}.fasta").read_text() for n in inputs}
    return j, ev.from_job(j, payload, texts, crosscheck.for_job(j, payload, texts))


@needs_emboss
def test_evidence_end_to_end_protein_pepstats(jm):
    j, e = _run(jm, "emboss.pepstats", {"sequence": LYS})
    ev.validate(e)
    mw = next(r for r in e["results"] if r["name"] == "molecular_weight")
    assert mw["unit"] == "Da" and mw["value"] == pytest.approx(16537.02, abs=0.01)
    assert e["input"]["sequence"]["sha256"] == j["config"]["inputs_sha256"]["sequence"]
    assert e["verification"]["release_validation"]["applies_to"] == "engine build, not this run"
    if HAS_BIO:
        assert e["verification"]["status"] == "cross-checked"
        c = e["verification"]["checks"][0]
        assert c["executed"] and abs(c["reference_value"] - 16537.02) / 16537.02 < crosscheck.MW_REL_TOL
    else:
        assert e["verification"]["status"] == "reference-only"


@needs_emboss
@pytest.mark.parametrize("tool,a,b", [("emboss.needle", ">a\n" + DNA, ">b\n" + DNA[10:70]),
                                      ("emboss.water", ">a\n" + DNA, ">b\n" + DNA[10:70]),
                                      ("emboss.needle", LYS, CHK)])
def test_evidence_end_to_end_alignment_score_second_reference(jm, tool, a, b):
    j, e = _run(jm, tool, {"asequence": a, "bsequence": b})
    score = next(r for r in e["results"] if r["name"] == "score")["value"]
    if not HAS_BIO:
        pytest.skip("Biopython not installed")
    c = e["verification"]["checks"][0]
    assert c["executed"] and c["agree"], c
    assert c["reference_value"] == pytest.approx(score, abs=crosscheck.SCORE_ABS_TOL)


def test_failed_job_evidence_is_not_run():
    j = {"id": "x", "tool": "emboss.pepstats", "status": "failed", "config": {"params": {}, "inputs_sha256": {}}}
    e = ev.from_job(j, {}, {"sequence": ">a\nMK\n"}, [])
    assert e["verification"]["status"] == "not-run" and e["results"] == []


def test_pi_is_not_cross_checked_on_purpose():
    j = {"tool": "emboss.iep", "status": "done", "params": {}}
    assert crosscheck.for_job(j, {"results": []}, {}) == []
