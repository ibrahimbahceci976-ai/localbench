"""Infrastructure tests: atomic files, state DB, budget gates, checkpoints, registry, Galaxy import."""
import json
import os
import pathlib
import stat

import pytest

from localbench import fsutil
from localbench.checkpoint import STAGES, Checkpoints
from localbench.registry.acd import parse_acd
from localbench.registry.catalog import ACD_DIR, Catalog
from localbench.registry.galaxy import coverage, parse_galaxy
from localbench.registry.schema import coerce
from localbench.research import abliteration as ab
from localbench.state import State

ROOT = fsutil.ROOT


def test_atomic_write_and_write_once(tmp_path):
    p = tmp_path / "a" / "x.json"
    fsutil.atomic_write_json(p, {"a": 1})
    assert json.loads(p.read_text()) == {"a": 1}
    assert not list(p.parent.glob("*.tmp"))
    b = tmp_path / "base.txt"
    fsutil.write_baseline(b, b"original")
    with pytest.raises(FileExistsError):
        fsutil.write_baseline(b, b"changed")
    assert b.read_bytes() == b"original"
    assert not os.stat(b).st_mode & stat.S_IWRITE


@pytest.fixture
def state(tmp_path):
    return State(tmp_path / "state.db")


def test_budget_never_silently_increases_and_spend_is_conservative(state):
    state.set_budget("t", 2.0)
    state.set_budget("t", 5.0)
    assert state.budget("t")["limit_usd"] == 2.0
    state.record_call(tool="t", status="ok", est_cost_usd=0.30, reported_cost_usd=0.10)
    state.record_call(tool="t", status="transport_error", est_cost_usd=0.25)
    state.record_call(tool="t", status="not_sent", est_cost_usd=9.0)
    assert state.spent("t") == pytest.approx(0.55)


def test_research_send_refuses_without_switch_and_approval(state, monkeypatch, tmp_path):
    monkeypatch.setattr(ab, "load_config", lambda: {**ab.DEFAULT_CONFIG, "prices": {
        "abliterated-model": {"prompt": 1e-6, "completion": 4e-6, "request": 0.0}}})
    cl = ab.AbliterationClient(state)
    req = tmp_path / "001.request.json"
    fsutil.atomic_write_json(req, {"body": {"model": "abliterated-model", "max_tokens": 1000,
                                            "messages": [{"role": "user", "content": "x" * 3000}]}})
    with pytest.raises(ab.NotApproved):
        cl.send("t", str(req))                       # paid_calls_enabled is False
    cl.cfg["paid_calls_enabled"] = True
    with pytest.raises(ab.NotApproved):
        cl.send("t", str(req))                       # budget not approved
    state.set_budget("t", 2.0)
    state.approve_budget("t", "tester")
    state.record_call(tool="t", status="ok", est_cost_usd=1.999, reported_cost_usd=1.999)
    with pytest.raises(ab.BudgetError):
        cl.send("t", str(req))                       # would exceed remaining budget -> no network call


def test_worst_case_cost_and_check(state, monkeypatch):
    monkeypatch.setattr(ab, "load_config", lambda: {**ab.DEFAULT_CONFIG, "prices": {
        "abliterated-model": {"prompt": 2e-6, "completion": 8e-6, "request": 0.0}}})
    cl = ab.AbliterationClient(state)
    assert cl.worst_case_cost(10000, 16000) == pytest.approx(0.02 + 0.128)
    chk = cl.budget_check("t", 10000, 16000)
    assert chk["allowed"] and chk["worst_case_next"] == pytest.approx(0.148 * 1.25, abs=1e-6)  # 25 % margin


def test_checkpoint_resume(tmp_path, monkeypatch, state):
    cp = Checkpoints(state)
    cp.dir = tmp_path
    assert cp.resume("x") == STAGES[0]
    cp.mark("x", STAGES[0], "done")
    cp.mark("x", STAGES[1], "skipped")
    assert cp.resume("x") == STAGES[2]
    cp2 = Checkpoints(state)
    cp2.dir = tmp_path
    assert cp2.resume("x") == STAGES[2]          # survives a new session


def test_acd_parser_five_tools():
    specs = {t: parse_acd(ACD_DIR / f"{t}.acd") for t in ("pepstats", "iep", "needle", "water", "pepinfo")}
    assert [p.name for p in specs["needle"].params if p.type == "sequence"] == ["asequence", "bsequence"]
    gap = specs["needle"].param("gapopen")
    assert (gap.default, gap.minimum, gap.maximum, gap.level) == (10.0, 0.0, 100.0, "standard")
    assert specs["iep"].param("step").default == 0.5
    assert specs["pepstats"].param("termini").default is True
    hw = specs["pepinfo"].param("hwindow")
    assert hw.maximum is None and any("sequence.length" in u for u in hw.unsupported)   # explicit, not guessed
    assert specs["iep"].param("outfile").condition == "$(report)"


def test_coerce_validation():
    p = parse_acd(ACD_DIR / "needle.acd").param("gapopen")
    assert coerce(p, "5") == 5.0
    with pytest.raises(ValueError):
        coerce(p, 101)
    with pytest.raises(ValueError):
        coerce(p, "abc")


def test_galaxy_import_and_coverage():
    g = parse_galaxy(ROOT / "sources/galaxy/tools-iuc-emboss_5-d365473052e1/emboss_iep.xml")
    assert g.version == "5.0.0.1" and g.command["executed"] is False
    assert {p.name for p in g.params} == {"input1", "step", "amino", "termini"}
    c = coverage(Catalog().get("emboss.iep"), g)
    assert "disulphides" in c["acd_not_exposed"] and "step" in c["acd_exposed_by_galaxy"]
