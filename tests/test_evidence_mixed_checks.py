"""An evidence card whose checks are partly executed and partly not (engine/localbench/evidence.py).

A cross-check can honestly decline to run: Biopython exposes no oracle for the case, the caller gave no
reference sequence, or the input uses letters the reference cannot score. Those checks are recorded with
``executed: false``, ``agree: null`` and a reason -- the schema says "A check counts only when executed",
and the status is derived from the executed subset alone.

``validate`` used to read the whole list instead, so the moment one check declined, the card was refused
and the job came back with ``evidence_error`` and no evidence at all. These tests pin the rule from both
ends: a mixed list is accepted, an empty or disagreeing executed subset is still rejected, and the three
real inputs that used to lose their card now keep it.
"""
from __future__ import annotations

import json
import pathlib
import sys
import urllib.error
import urllib.request

import pytest

from test_ui import base, get  # noqa: F401  (pytest fixture)

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "engine"))

from localbench import evidence  # noqa: E402

TOOL = {"id": "native.demo", "version": "1.0", "engine": "LocalBench native"}
RESULTS = [{"name": "score", "value": 1.0, "unit": None}]


def card(status, checks):
    return evidence.make(TOOL, {"sequence": "ACGT"}, {}, RESULTS,
                         verification={"status": status, "checks": checks})


def ran(name="tm_c", agree=True):
    return {"name": name, "executed": True, "agree": agree, "reference": "Biopython 1.85",
            "reference_value": 54.32, "engine_value": 54.32, "tolerance": 0.05}


def skipped(name="alignment_score", reason="no reference sequence was given"):
    return {"name": name, "executed": False, "agree": None, "reference": None,
            "reference_value": None, "engine_value": None, "reason": reason}


# ---------------------------------------------------------------- the rule itself
def test_a_card_is_accepted_when_some_checks_ran_and_others_honestly_did_not():
    rec = card("cross-checked", [ran(), skipped()])
    evidence.validate(rec)                                   # must not raise
    assert rec["verification"]["status"] == "cross-checked"
    assert [c["executed"] for c in rec["verification"]["checks"]] == [True, False]
    assert rec["evidence_id"].startswith("ev-")

    # the same holds when the executed check disagreed
    dis = card("disagreement", [ran(agree=False), skipped()])
    evidence.validate(dis)
    assert dis["verification"]["status"] == "disagreement"


def test_a_card_claiming_a_cross_check_without_any_executed_check_is_still_refused():
    """The honesty guarantee: no card may claim agreement when nothing actually ran."""
    for checks in ([], [skipped()], [skipped("a"), skipped("b")]):
        with pytest.raises(ValueError, match="at least one executed check"):
            card("cross-checked", checks)
        with pytest.raises(ValueError, match="at least one executed check"):
            card("disagreement", checks)


def test_a_cross_checked_card_is_still_refused_when_an_executed_check_disagrees():
    with pytest.raises(ValueError, match="every executed check to agree"):
        card("cross-checked", [ran(), ran("gc_percent", agree=False)])
    # a not-run check must not be read as a disagreement, which is exactly the old bug
    evidence.validate(card("cross-checked", [ran(), skipped(), ran("gc_percent")]))


def test_reference_only_and_not_run_still_accept_an_all_declined_list():
    evidence.validate(card("reference-only", [skipped("a"), skipped("b")]))
    evidence.validate(card("not-run", []))


# ---------------------------------------------------------------- the inputs that used to lose their card
def _post(base_url, body):
    req = urllib.request.Request(base_url + "/api/jobs", json.dumps(body).encode(),
                                 {"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read())


def _run(base_url, body):
    import server
    code, job = _post(base_url, body)
    assert code == 201, job
    server.JOBS.wait(job["id"])
    with urllib.request.urlopen(base_url + f"/api/jobs/{job['id']}") as r:
        return json.loads(r.read())


def _evidence(base_url, job_id):
    with urllib.request.urlopen(base_url + f"/api/jobs/{job_id}/evidence") as r:
        assert r.status == 200
        return json.loads(r.read())


def test_the_shipped_sanger_quality_example_keeps_its_evidence_card(base):
    """Its trace carries no reference sequence, so `alignment_score` cannot run -- the card must survive."""
    ex = get(base + "/api/native/examples")
    ex = json.loads(ex[2]) if isinstance(ex, tuple) else ex
    scenario = ex["native.sanger"]["quality"]
    p = _run(base, {"tool": "native.sanger", "inputs": scenario.get("inputs", {}),
                    "params": scenario.get("params", {}), "mode": "expert"})
    assert p["status"] == "done"
    assert "evidence_error" not in p, p.get("evidence_error")
    ev = _evidence(base, p["id"])
    evidence.validate(ev)
    v = ev["verification"]
    assert [c["executed"] for c in v["checks"]].count(False) >= 1      # a check did decline
    assert any(c["executed"] for c in v["checks"])                    # and another did run
    assert v["status"] == "cross-checked"
    declined = [c for c in v["checks"] if not c["executed"]]
    assert all(c.get("reason") for c in declined)                     # each says why, in the card


def test_a_tight_sanger_trim_cutoff_keeps_its_evidence_card(base):
    """Biopython's abi-trim is fixed at 0.05, so `trim_window` cannot be compared at 0.01."""
    ex = get(base + "/api/native/examples")
    ex = json.loads(ex[2]) if isinstance(ex, tuple) else ex
    scenario = next(iter(ex["native.sanger"].values()))
    params = dict(scenario.get("params", {}))
    params["trim_cutoff"] = 0.01
    p = _run(base, {"tool": "native.sanger", "inputs": scenario.get("inputs", {}),
                    "params": params, "mode": "expert"})
    assert p["status"] == "done" and "evidence_error" not in p
    ev = _evidence(base, p["id"])
    evidence.validate(ev)
    assert ev["verification"]["status"] in ("cross-checked", "reference-only")


def test_an_alignment_with_iupac_letters_keeps_its_evidence_card(base):
    """`pairwise_score` has no Biopython oracle for ambiguity codes; the rest of the card still stands."""
    fasta = ">a\nACGTACGTNRYACGTACGT\n>b\nACGTACGTNRYACGTACGT\n>c\nACGTACGTACGTACGTACGT\n"
    p = _run(base, {"tool": "native.msa", "inputs": {"sequences": fasta},
                    "params": {"seq_type": "dna"}, "mode": "expert"})
    assert p["status"] == "done" and "evidence_error" not in p
    ev = _evidence(base, p["id"])
    evidence.validate(ev)
    v = ev["verification"]
    assert any(not c["executed"] for c in v["checks"])
    assert v["status"] in ("cross-checked", "reference-only")
