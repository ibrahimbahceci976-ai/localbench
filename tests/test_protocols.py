"""library/protocols/*.json: ordered runs over the ONE job engine (rea.protocols + the HTTP routes).

Two things are checked here. First, that the pack on disk is consistent with the example catalogue and
still matches the expectation file it was generated from - a pack that quietly went stale would turn the
self-check into theatre. Second, that running it really does reproduce the recorded values, through the
same job API the bench uses.
"""
from __future__ import annotations

import hashlib
import json
import pathlib
import threading
import urllib.error
import urllib.request

import pytest

from rea import examples as ex
from rea import protocols as pr
from rea.backends import emboss as E
from rea.fsutil import ROOT

PACK_ID = "referans"
EXPECTED = ROOT / "examples" / "EXPECTED.json"
CAT = ex.load()
PACK = pr.load(PACK_ID)
emboss = pytest.mark.skipif(not E.available("pepstats"), reason="EMBOSS reference binaries not built")


# ---------------------------------------------------------------- the pack as data
def test_every_pack_in_the_library_loads():
    assert PACK_ID in pr.ids()
    for pid in pr.ids():
        p = pr.load(pid)
        assert p["id"] == pid and p["steps"]


def test_every_step_points_at_a_real_example_and_agrees_with_it():
    for st in PACK["steps"]:
        rec = CAT[st["example"]]                     # KeyError here = a step with no example
        assert st["kind"] == rec["kind"], f"{st['id']}: kind differs from the example"
        if st.get("scenario"):
            assert not st.get("substitute"), f"{st['id']}: a scenario step takes no outside input"
        else:
            assert st["substitute"] in rec["inputs"], f"{st['id']}: substitute is not an input of the example"


def test_pack_was_generated_from_the_expectation_file_as_it_is_now():
    """A stale pack is detectable: the generator records the digest of the file it read."""
    assert PACK["source"] == "examples/EXPECTED.json"
    digest = hashlib.sha256(EXPECTED.read_bytes()).hexdigest()
    assert PACK["source_sha256"] == digest, "run tools/make_protocol_pack.py: EXPECTED.json has changed"
    runs = json.loads(EXPECTED.read_text(encoding="utf-8"))["runs"]
    assert [s["id"] for s in PACK["steps"]] == list(runs), "step order follows the expectation file"
    for st in PACK["steps"]:
        assert st["expect"]["status"] == runs[st["id"]]["status"]


def test_expected_values_are_not_empty_for_the_runs_that_succeed():
    ok = [s for s in PACK["steps"] if s["expect"]["status"] == "done"]
    assert len(ok) >= 8
    for st in ok:
        assert st["expect"]["result"], f"{st['id']}: nothing to compare against"


def test_every_scenario_example_is_used_by_a_step_that_expects_trouble():
    """Cross-check of the two data layers: a scenario in the catalogue has an unhappy expectation."""
    used = {}
    for st in PACK["steps"]:
        used.setdefault(st["example"], []).append(st)
    for eid, rec in CAT.items():
        if not rec["scenario"]:
            continue
        assert eid in used, f"{eid} is marked as a scenario but no step ever runs it"
        assert any(s["expect"]["status"] != "done" or s["expect"]["warnings"] for s in used[eid]), \
            f"{eid}: every step using it expects a clean result"
    for st in PACK["steps"]:
        if st.get("scenario"):
            e = st["expect"]
            assert e["status"] != "done" or e["warnings"], f"{st['id']}: a scenario step expects nothing unusual"
            if e["status"] == "rejected":
                assert e.get("error"), f"{st['id']}: a refusal without a message"


# ---------------------------------------------------------------- plan
def test_plan_leaves_out_scenarios_the_other_kind_and_repeated_tools():
    plan = pr.plan(PACK, "protein")
    runs = [p["step"] for p in plan if p["run"]]
    reasons = {p["step"]: p["reason"] for p in plan if not p["run"]}
    assert len(plan) == len(PACK["steps"]) and runs, "every step is accounted for"
    tools = [pr.step(PACK, s)["tool"] for s in runs]
    assert len(tools) == len(set(tools)), "a tool runs once per plan"
    assert all(not pr.step(PACK, s).get("scenario") for s in runs)
    assert any(r == pr.SKIP_SCENARIO for r in reasons.values())
    assert any(r == pr.SKIP_DUPLICATE for r in reasons.values())
    assert reasons.get("dna_needle") == f"{pr.SKIP_KIND}:dna"
    dna = [p["step"] for p in pr.plan(PACK, "dna") if p["run"]]
    assert dna == ["dna_needle"]


# ---------------------------------------------------------------- inputs
def test_pack_input_is_the_steps_own_example():
    st = pr.step(PACK, "lizozim_pepstats")
    inputs, source = pr.resolve_inputs(st, None, CAT)
    assert inputs == CAT["lysozyme_human"]["inputs"]
    assert source == {"mode": "pack", "example": "lysozyme_human", "label": CAT["lysozyme_human"]["label"],
                      "kind": "protein", "substituted": []}


def test_chosen_example_replaces_only_what_it_covers():
    """A single sequence fills the first half of a pair; a pair example fills both halves.

    Both are on purpose, and the interface says which happened (source["substituted"]), because
    "the second sequence always comes from the pack" would be wrong for the second case.
    """
    st = pr.step(PACK, "lizozim_needle")             # asequence + bsequence
    inputs, source = pr.resolve_inputs(st, ("example", "ubiquitin"), CAT)
    assert inputs["asequence"] == CAT["ubiquitin"]["inputs"]["sequence"]
    assert inputs["bsequence"] == CAT["lysozyme_pair"]["inputs"]["bsequence"], "the pair keeps its partner"
    assert source["mode"] == "example" and source["substituted"] == ["asequence"]
    both, s2 = pr.resolve_inputs(st, ("example", "lysozyme_pair"), CAT)
    assert both == CAT["lysozyme_pair"]["inputs"] and s2["substituted"] == ["asequence", "bsequence"]


def test_own_text_goes_into_the_substitute_input():
    st = pr.step(PACK, "lizozim_pepstats")
    inputs, source = pr.resolve_inputs(st, ("text", ">benim\nMKVLA\n"), CAT)
    assert inputs == {"sequence": ">benim\nMKVLA\n"}
    assert source["mode"] == "text" and source["substituted"] == ["sequence"] and source["example"] is None


def test_own_text_is_labelled_rather_than_left_blank():
    """An empty label/kind read as "source unknown" in the report (audit 22.12.2026, small item 4)."""
    st = pr.step(PACK, "lizozim_pepstats")
    _, source = pr.resolve_inputs(st, ("text", ">benim\nMKVLA\n"), CAT)
    assert source["label"] == pr.OWN_TEXT_LABEL and source["label"].strip()
    assert source["kind"] == st.get("kind", ""), "the user's text went into this step's own input slot"
    _, pack_source = pr.resolve_inputs(st, None, CAT)
    assert pack_source["label"] != source["label"], "the pack example keeps its own label"


@pytest.mark.parametrize("step_id,own", [
    ("hata_gecersiz", ("text", ">x\nMKV\n")),        # scenario steps only make sense on their own example
    ("lizozim_pepstats", ("text", "   ")),
    ("lizozim_pepstats", ("file", "x")),
])
def test_requests_the_step_cannot_serve_are_value_errors(step_id, own):
    with pytest.raises(ValueError):
        pr.resolve_inputs(pr.step(PACK, step_id), own, CAT)


def test_unknown_ids_are_key_errors_so_the_server_can_answer_404():
    for bad in ("yok", "", "../gizli"):
        with pytest.raises(KeyError):
            pr.load(bad)
    with pytest.raises(KeyError):
        pr.step(PACK, "olmayan_adim")
    with pytest.raises(KeyError):
        pr.resolve_inputs(pr.step(PACK, "lizozim_pepstats"), ("example", "olmayan"), CAT)


def test_malformed_pack_is_reported_with_the_file_name(tmp_path, monkeypatch):
    monkeypatch.setattr(pr, "DIR", tmp_path)
    (tmp_path / "bozuk.json").write_text(json.dumps(
        {"schema": pr.SCHEMA, "id": "bozuk", "title": "T",
         "steps": [{"id": "a", "tool": "emboss.pepstats", "example": "lysozyme_human", "params": {},
                    "expect": {"status": "done"}},
                   {"id": "a", "tool": "emboss.iep", "example": "lysozyme_human", "params": {},
                    "expect": {"status": "done"}}]}), encoding="utf-8")
    with pytest.raises(pr.ProtocolError) as e:
        pr.load("bozuk")
    assert "bozuk.json" in str(e.value) and "duplicate step id" in str(e.value)


# ---------------------------------------------------------------- comparison
def actual_of(step_id: str) -> dict:
    """The expectation of a step turned into what the engine would report for it."""
    e = pr.step(PACK, step_id)["expect"]
    return {"status": e["status"], "warnings": list(e.get("warnings") or []),
            "results": e.get("result"), "error": e.get("error")}


def test_comparison_passes_when_the_values_come_back_unchanged():
    for step_id in ("lizozim_pepstats", "lizozim_pepinfo", "hata_gecersiz", "uyari_belirsiz"):
        st = pr.step(PACK, step_id)
        check = pr.compare(st["expect"], actual_of(step_id))
        assert check["verdict"] == "pass", (step_id, check["failed"])
        assert check["checked"] > 1 and not check["failed"]


def test_a_changed_scientific_value_fails_the_step():
    actual = actual_of("lizozim_pepstats")
    actual["results"] = [dict(actual["results"][0])]
    field = "molecular_weight" if "molecular_weight" in actual["results"][0] else \
        next(k for k, v in actual["results"][0].items() if isinstance(v, (int, float)))
    actual["results"][0][field] = float(actual["results"][0][field]) * 1.01
    check = pr.compare(pr.step(PACK, "lizozim_pepstats")["expect"], actual)
    assert check["verdict"] == "fail" and check["failed"] == [field]
    row = next(r for r in check["rows"] if r["field"] == field)
    assert row["delta"] and row["expected"] != row["actual"]


def test_float_noise_inside_the_tolerance_still_passes():
    actual = actual_of("lizozim_pepstats")
    actual["results"] = [dict(actual["results"][0])]
    field = next(k for k, v in actual["results"][0].items() if isinstance(v, float) and v)
    actual["results"][0][field] = actual["results"][0][field] * (1 + pr.TOLERANCE / 10)
    assert pr.compare(pr.step(PACK, "lizozim_pepstats")["expect"], actual)["verdict"] == "pass"


def test_a_warning_that_stopped_appearing_fails_the_step():
    st = pr.step(PACK, "uyari_belirsiz")
    assert st["expect"]["warnings"], "this step exists for its warning"
    actual = actual_of("uyari_belirsiz")
    actual["warnings"] = []
    assert pr.compare(st["expect"], actual)["failed"] == ["warnings"]
    extra = actual_of("lizozim_pepstats")
    extra["warnings"] = ["beklenmeyen uyari"]
    assert pr.compare(pr.step(PACK, "lizozim_pepstats")["expect"], extra)["failed"] == ["warnings"]


def test_a_refusal_with_a_different_message_or_no_refusal_at_all_fails():
    st = pr.step(PACK, "hata_gecersiz")
    other = actual_of("hata_gecersiz")
    other["error"] = "baska bir sebep"
    assert pr.compare(st["expect"], other)["failed"] == ["error"]
    accepted = {"status": "done", "warnings": [], "results": [], "error": None}
    assert pr.compare(st["expect"], accepted)["verdict"] == "fail"


def test_a_missing_record_fails_before_the_fields_are_compared():
    st = pr.step(PACK, "coklu_pepstats")
    assert len(st["expect"]["result"]) > 1
    actual = actual_of("coklu_pepstats")
    actual["results"] = actual["results"][:1]
    check = pr.compare(st["expect"], actual)
    assert check["failed"] == ["records"]


# ---------------------------------------------------------------- HTTP
@pytest.fixture(scope="module")
def base():
    import server
    srv = server.ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}"
    srv.shutdown()


def get(base, path):
    with urllib.request.urlopen(base + path) as r:
        return json.loads(r.read())


def post(base, path, body):
    req = urllib.request.Request(base + path, json.dumps(body).encode(), {"Content-Type": "application/json"})
    with urllib.request.urlopen(req) as r:
        return r.status, json.loads(r.read())


def test_catalogue_route_counts_the_steps(base):
    packs = {p["id"]: p for p in get(base, "/api/protocols")}
    p = packs[PACK_ID]
    assert p["steps"] == len(PACK["steps"])
    assert p["scenario_steps"] == sum(1 for s in PACK["steps"] if s.get("scenario")) > 0
    assert p["title"] and p["description"] and p["source"] == "examples/EXPECTED.json"


def test_pack_route_carries_the_plan_for_a_sequence_the_user_brings(base):
    p = get(base, f"/api/protocols/{PACK_ID}")
    assert [s["id"] for s in p["steps"]] == [s["id"] for s in PACK["steps"]]
    assert p["own_plan"]["protein"] == pr.plan(PACK, "protein")
    assert p["own_plan"]["dna"] == pr.plan(PACK, "dna")


def test_examples_route_serves_the_manifest(base):
    cat = get(base, "/api/examples")
    assert set(cat) == set(CAT)
    assert cat["lysozyme_human"]["inputs"]["sequence"] == CAT["lysozyme_human"]["inputs"]["sequence"]
    assert [e for e in cat.values() if e["starter"]], "the launcher needs its starters"


def test_unknown_pack_and_step_are_not_found(base):
    with pytest.raises(urllib.error.HTTPError) as e:
        get(base, "/api/protocols/olmayan")
    assert e.value.code == 404
    with pytest.raises(urllib.error.HTTPError) as e:
        post(base, f"/api/protocols/{PACK_ID}/steps/olmayan_adim", {})
    assert e.value.code == 404


@emboss
def test_a_step_on_its_own_example_reproduces_the_recorded_values(base):
    s, out = post(base, f"/api/protocols/{PACK_ID}/steps/lizozim_pepstats", {})
    assert s == 200 and out["compared"] is True
    assert out["status"] == "done" and out["check"]["verdict"] == "pass"
    assert out["job_id"] and out["config_hash"], "a protocol step is an ordinary job"
    assert out["input"]["mode"] == "pack" and out["tool"] == "emboss.pepstats"


@emboss
def test_a_scenario_step_is_refused_exactly_as_recorded(base):
    s, out = post(base, f"/api/protocols/{PACK_ID}/steps/hata_gecersiz", {})
    assert s == 200 and out["status"] == "rejected" and out["check"]["verdict"] == "pass"
    assert out["error"] == pr.step(PACK, "hata_gecersiz")["expect"]["error"]
    assert "job_id" not in out, "nothing started: the input was refused first"


@emboss
def test_a_warning_step_still_produces_a_result(base):
    _, out = post(base, f"/api/protocols/{PACK_ID}/steps/uyari_belirsiz", {})
    assert out["status"] == "done" and out["warnings"] and out["check"]["verdict"] == "pass"


@emboss
def test_the_same_step_on_the_users_own_input_has_nothing_to_compare(base):
    text = CAT["ubiquitin"]["inputs"]["sequence"]
    s, out = post(base, f"/api/protocols/{PACK_ID}/steps/lizozim_pepstats", {"text": text})
    assert s == 200 and out["status"] == "done" and out["compared"] is False
    assert "check" not in out and "expect" not in out
    assert out["input"]["mode"] == "text" and out["input"]["substituted"] == ["sequence"]
    assert out["results"], "the same tool, the same engine, a plain report"
    # the same sequence through the ordinary job route gives the same configuration
    _, job = post(base, "/api/jobs", {"tool": "emboss.pepstats", "params": {},
                                      "inputs": {"sequence": text}, "mode": "expert"})
    assert job["config"]["config_hash"] == out["config_hash"]


@emboss
def test_an_example_from_the_catalogue_can_be_fed_to_a_step(base):
    _, out = post(base, f"/api/protocols/{PACK_ID}/steps/lizozim_needle", {"example": "ubiquitin"})
    assert out["status"] == "done" and out["compared"] is False
    assert out["input"]["example"] == "ubiquitin" and out["input"]["substituted"] == ["asequence"]


@emboss
def test_a_scenario_step_refuses_the_users_own_input(base):
    with pytest.raises(urllib.error.HTTPError) as e:
        post(base, f"/api/protocols/{PACK_ID}/steps/hata_bos", {"text": ">x\nMKVLAGIWSTR\n"})
    assert e.value.code == 400 and "scenario" in json.loads(e.value.read())["error"]


@pytest.mark.parametrize("body,says", [
    ({"text": 5}, "text"),                     # a number where the sequence should be
    ({"text": None}, "text"),                  # an empty field from a form
    ({"example": ""}, "example"),              # nothing picked in the example list
    ({"example": 7}, "example"),
    ({"sequence": ">x\nMKV"}, "unexpected"),   # the right idea under the wrong field name
])
@emboss
def test_a_malformed_request_is_refused_instead_of_quietly_running_the_example(base, body, says):
    """A broken field must never be read as "run your own example and compare it".

    Otherwise the screen would show a self-check that passes while the sequence the user handed over
    was never looked at.
    """
    with pytest.raises(urllib.error.HTTPError) as e:
        post(base, f"/api/protocols/{PACK_ID}/steps/lizozim_pepstats", body)
    assert e.value.code == 400 and says in json.loads(e.value.read())["error"]


@emboss
def test_the_whole_pack_runs_and_every_step_matches(base):
    failed = {}
    for st in PACK["steps"]:
        _, out = post(base, f"/api/protocols/{PACK_ID}/steps/{st['id']}", {})
        if out["check"]["verdict"] != "pass":
            failed[st["id"]] = out["check"]["failed"]
    assert not failed, failed


@emboss
def test_running_a_step_leaves_an_evidence_record_behind(base):
    _, out = post(base, f"/api/protocols/{PACK_ID}/steps/lizozim_iep", {})
    ev = get(base, f"/api/jobs/{out['job_id']}/evidence")
    assert ev["tool"]["id"] == "emboss.iep" and ev["provenance"]["config_hash"] == out["config_hash"]
    assert ev["evidence_id"].startswith("ev-")
