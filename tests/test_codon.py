"""Unit, edge-case, determinism and Biopython cross-check tests for native.codon."""
from __future__ import annotations

import math
import pathlib
import socket
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "engine"))

from localbench import crosscheck, evidence  # noqa: E402
from localbench.jobs import JobManager  # noqa: E402
from localbench.native import codon, examples_data, registry  # noqa: E402
from localbench.native.base import ToolError  # noqa: E402
from localbench.state import State  # noqa: E402


def test_codon_is_registered_and_documented():
    assert "native.codon" in registry.ids()
    assert registry.ids() == sorted(registry.ids())
    spec = registry.describe("native.codon")
    assert spec["backend"] == "python:localbench.native.codon"
    assert "10.1093/nar/15.3.1281" in " ".join(spec["references"])
    assert "10.1093/bioinformatics/btaa558" in " ".join(spec["references"])
    assert "native.codon" in evidence.NATIVE_LIMITATIONS
    assert len(evidence.NATIVE_LIMITATIONS["native.codon"]) == 4
    assert any("stop codon" in s.lower() for s in evidence.NATIVE_LIMITATIONS["native.codon"])


def test_offline_only_hosts_never_open_a_network_socket(monkeypatch):
    def _deny(*a, **kw):
        raise AssertionError("network access is forbidden for native.codon")

    monkeypatch.setattr(socket, "create_connection", _deny)
    hosts = codon.available_hosts()
    assert len(hosts) == 9
    host_ids = {h["id"] for h in hosts}
    assert {"e_coli_316407", "s_cerevisiae_4932", "h_sapiens_9606"} <= host_ids
    for h in hosts:
        tbl = codon.load_local_codon_table(h["id"])
        assert len(tbl) == 21 and "*" in tbl


def test_cai_matches_sharp_and_li_1987_formula():
    table = codon.load_local_codon_table("e_coli_316407")
    weights = codon.codon_weights(table)

    # Optimal synonymous codons for L, A, G, R -> every w_i == 1.0 -> CAI == 1.0
    best_l = max(table["L"], key=table["L"].get)
    best_a = max(table["A"], key=table["A"].get)
    best_g = max(table["G"], key=table["G"].get)
    best_r = max(table["R"], key=table["R"].get)
    opt_seq = "ATG" + best_l + best_a + best_g + best_r + "TGG" + "TAA"
    assert codon.compute_cai(opt_seq, table) == 1.0

    # Mixed rare & optimal codons: verify geometric mean excluding M, W, *
    test_seq = "ATG" + "AGA" + "CTA" + "ATA" + "CCC" + "TGG" + "TAG"
    expected = round(math.exp(sum(math.log(weights[c]) for c in ("AGA", "CTA", "ATA", "CCC")) / 4), 4)
    assert codon.compute_cai(test_seq, table) == expected

    # Sequence containing only single-codon amino acids (M, W) + stop -> vacuous CAI == 1.0
    assert codon.compute_cai("ATGATGTGGTAG", table) == 1.0


def test_demo_cds_optimisation_improves_cai_clears_sites_and_preserves_protein():
    from Bio.Seq import Seq

    fasta = examples_data.codon_demo_fasta()
    inp, warns = codon.TOOL.prepare({}, {"sequence": fasta})
    assert warns == []
    res = codon.TOOL.run({}, inp)

    assert res["translation_verified"] is True
    assert res["all_constraints_passed"] is True
    assert res["length_nt"] == 210
    assert res["n_codons"] == 70
    assert res["has_terminal_stop"] is True

    # Independent Biopython translation identity check
    assert str(Seq(res["original_sequence"]).translate(table=1)) == res["protein_sequence"]
    assert str(Seq(res["optimized_sequence"]).translate(table=1)) == res["protein_sequence"]

    # CAI improves strongly, rare codons drop, homopolymer <= 5, GC inside bounds
    assert res["before"]["cai"] < 0.25
    assert res["after"]["cai"] > 0.75
    assert res["diff"]["cai_delta"] > 0.50
    assert res["after"]["rare_codon_pct"] < res["before"]["rare_codon_pct"]
    assert res["before"]["max_homopolymer_run"] == 9
    assert res["after"]["max_homopolymer_run"] <= 5
    assert 35.0 <= res["after"]["gc_pct"] <= 65.0
    assert 35.0 <= res["after"]["min_gc_window_pct"] <= res["after"]["max_gc_window_pct"] <= 65.0

    # All 4 forbidden sites removed (EcoRI, BamHI, HindIII, BsaI)
    assert res["before"]["forbidden_site_total"] == 4
    assert res["after"]["forbidden_site_total"] == 0
    assert res["diff"]["sites_removed"] == 4
    assert all(e["before_hits"] == 1 and e["after_hits"] == 0 for e in res["avoided_enzymes"])


def test_iupac_and_non_palindromic_restriction_sites_counted_and_removed():
    # Contains BstEII (GGTNACC -> GGTAACC), HincII (GTYRAC -> GTTAAC), and reverse-strand BsaI (GAGACC)
    seq = "ATG" "GGT" "AAC" "CAT" "GTT" "AAC" "AGA" "GAC" "CAG" "CTA" "ATA" "CCC" "TAG"
    counts = codon.count_enzyme_sites(seq, ["BstEII", "HincII", "BsaI"])
    assert counts == {"BstEII": 1, "HincII": 1, "BsaI": 1}

    params = {
        "host": "e_coli_316407",
        "gc_min": 0.25,
        "gc_max": 0.75,
        "gc_window": 0,
        "avoid_enzymes": "BstEII,HincII,BsaI",
        "max_homopolymer": 6,
        "seed": 7,
    }
    inp, _ = codon.TOOL.prepare(params, {"sequence": seq})
    res = codon.TOOL.run(params, inp)
    assert res["translation_verified"] is True
    assert res["before"]["forbidden_sites"] == {"BstEII": 1, "HincII": 1, "BsaI": 1}
    assert res["after"]["forbidden_sites"] == {"BstEII": 0, "HincII": 0, "BsaI": 0}
    assert res["diff"]["sites_removed"] == 3


@pytest.mark.parametrize("host", ["e_coli_316407", "s_cerevisiae_4932", "h_sapiens_9606"])
def test_multiple_hosts_preserve_translation_and_improve_cai(host):
    fasta = examples_data.codon_demo_fasta()
    params = {"host": host, "gc_min": 0.25, "gc_max": 0.75, "avoid_enzymes": "EcoRI,BsaI"}
    inp, _ = codon.TOOL.prepare(params, {"sequence": fasta})
    res = codon.TOOL.run(params, inp)
    assert res["translation_verified"] is True
    assert res["host"] == host
    assert res["after"]["cai"] > res["before"]["cai"]
    assert res["after"]["forbidden_site_total"] == 0


def test_determinism_for_both_methods():
    fasta = examples_data.codon_demo_fasta()
    for method in ("use_best_codon", "match_codon_usage"):
        params = {"host": "e_coli_316407", "method": method, "seed": 123}
        inp, _ = codon.TOOL.prepare(params, {"sequence": fasta})
        r1 = codon.TOOL.run(params, inp)
        r2 = codon.TOOL.run(params, inp)
        assert r1["optimized_sequence"] == r2["optimized_sequence"]
        assert r1["after"] == r2["after"]
        assert r1["translation_verified"] is True


def test_partial_cds_and_non_atg_start_emit_warnings_and_succeed():
    # Starts with GTG (V) and has no terminal stop codon; shorter than 50 nt window
    seq = "GTGAGACTAATACCCGGACGA"  # 21 nt = 7 codons
    inp, warns = codon.TOOL.prepare({"gc_window": 50}, {"sequence": seq})
    assert len(warns) == 3  # short window + non-ATG + no terminal stop
    res = codon.TOOL.run({"gc_window": 50, "gc_min": 0.25, "gc_max": 0.75}, inp)
    assert res["has_terminal_stop"] is False
    assert res["gc_window"] == 0
    assert res["translation_verified"] is True
    assert res["protein_sequence"] == codon.translate_cds(seq)


@pytest.mark.parametrize(
    "bad_seq,substr",
    [
        ("", "boş"),
        (">only_header\n", "bulunamadı"),
        (">a\nATGGCTGCT\n>b\nATGGCTGCT\n", "birden fazla"),
        ("ATGGCTGAU", "RNA"),
        ("ATGGCTNNN", "geçersiz karakter"),
        ("ATGGCT", "çok kısa"),
        ("ATGGCTGCTG", "3'ün tam katı"),
        ("ATGGCTTAAATGCTG", "erken durdurma kodonu"),
        ("ATG" + "GCT" * 10_005, "çok uzun"),
    ],
)
def test_invalid_cds_raises_clean_tool_error(bad_seq, substr):
    with pytest.raises(ToolError) as exc:
        codon.parse_cds(bad_seq)
    assert exc.value.code == "invalid_input"
    assert exc.value.field == "sequence"
    assert substr in exc.value.message


@pytest.mark.parametrize(
    "params,field",
    [
        ({"host": "unknown_host_999"}, "host"),
        ({"method": "magic"}, "method"),
        ({"gc_min": 0.70, "gc_max": 0.60}, "gc_min"),
        ({"gc_min": 0.50, "gc_max": 0.52}, "gc_min"),
        ({"gc_min": 0.05}, "gc_min"),
        ({"gc_max": 0.95}, "gc_max"),
        ({"gc_window": 10}, "gc_window"),
        ({"max_homopolymer": 2}, "max_homopolymer"),
        ({"seed": -1}, "seed"),
        ({"avoid_enzymes": "NotAnEnzyme"}, "avoid_enzymes"),
        ({"avoid_enzymes": ",".join(list(codon.restriction.ENZYMES)[:21])}, "avoid_enzymes"),
    ],
)
def test_invalid_params_raise_tool_error(params, field):
    fasta = examples_data.codon_demo_fasta()
    with pytest.raises(ToolError) as exc:
        codon.TOOL.prepare(params, {"sequence": fasta})
    assert exc.value.code == "invalid_parameter"
    assert exc.value.field == field


def test_unsatisfiable_constraints_raise_invalid_parameter():
    # All-Lysine sequence (AAA/AAG only -> max possible GC is 33.3%), demand GC >= 80% -> impossible
    seq = "ATG" + "AAA" * 10 + "TAA"
    params = {"gc_min": 0.80, "gc_max": 0.85, "gc_window": 0, "avoid_enzymes": "", "max_homopolymer": 0}
    inp, _ = codon.TOOL.prepare(params, {"sequence": seq})
    with pytest.raises(ToolError) as exc:
        codon.TOOL.run(params, inp)
    assert exc.value.code == "invalid_parameter"


def test_job_manager_evidence_and_biopython_crosscheck(tmp_path):
    mgr = JobManager(workers=1, state=State(tmp_path / "state.db"))
    try:
        fasta = examples_data.codon_demo_fasta()
        job = mgr.submit("native.codon", {}, {"sequence": fasta}, mode="expert")
        done = mgr.wait(job["id"])
        assert done["status"] == "done"

        out_dir = ROOT / done["out_dir"]
        assert (out_dir / "optimized.fasta").exists()
        assert (out_dir / "result.json").exists()

        payload = {"results": codon.TOOL.run({}, {"sequence": fasta})}
        checks = crosscheck.for_job(done, payload, {"sequence": fasta})
        assert len(checks) == 2
        assert all(c["executed"] and c["agree"] for c in checks)
        assert {c["name"] for c in checks} == {"translation_identity", "gc_after_pct"}
        assert crosscheck.for_job({"tool": "native.codon", "status": "failed"}, payload, {}) == []
    finally:
        mgr.pool.shutdown(wait=True)


def test_crosscheck_codon_verifies_raw_inputs_text_and_detects_tampering():
    fasta = examples_data.codon_demo_fasta()
    inp, _ = codon.TOOL.prepare({}, {"sequence": fasta})
    res = codon.TOOL.run({}, inp)

    # Clean run agrees against raw inputs_text
    checks_ok = crosscheck.codon(res, {"sequence": fasta})
    assert len(checks_ok) == 2 and all(c["executed"] and c["agree"] for c in checks_ok)

    # Tampered original_sequence inside result must be caught against raw inputs_text
    tampered = dict(res, original_sequence="ATGGCTGCTTAA", optimized_sequence="ATGGCTGCTTAA",
                    protein_sequence="MAA*")
    checks_bad = crosscheck.codon(tampered, {"sequence": fasta})
    tr_check = next(c for c in checks_bad if c["name"] == "translation_identity")
    assert tr_check["executed"] is True and tr_check["agree"] is False

    # Missing inputs_text cannot claim agreement
    checks_missing = crosscheck.codon(res, {})
    assert checks_missing[0]["executed"] is False


def test_optimized_name_slugs_never_collide_and_terminal_stop_change_is_reported():
    # TAG terminal stop in E. coli is typically optimised to TAA -> must be reported explicitly
    fasta = ">demo_tag\nATGAGACTAATACCCGGACGATAG\n"
    res_ec = codon.TOOL.run({"host": "e_coli_316407", "gc_min": 0.25, "gc_max": 0.75,
                             "gc_window": 0, "avoid_enzymes": ""}, {"sequence": fasta})
    assert res_ec["optimized_name"] == "demo_tag_opt_e_coli"
    assert res_ec["original_stop_codon"] == "TAG"
    assert res_ec["optimized_stop_codon"] in codon.STOP_CODONS
    assert res_ec["stop_codon_changed"] is (res_ec["optimized_stop_codon"] != "TAG")

    res_mm = codon.TOOL.run({"host": "m_musculus_10090", "gc_min": 0.25, "gc_max": 0.75,
                             "gc_window": 0, "avoid_enzymes": ""}, {"sequence": fasta})
    res_mmd = codon.TOOL.run({"host": "m_musculus_domesticus_10092", "gc_min": 0.25, "gc_max": 0.75,
                              "gc_window": 0, "avoid_enzymes": ""}, {"sequence": fasta})
    assert res_mm["optimized_name"] == "demo_tag_opt_m_musculus"
    assert res_mmd["optimized_name"] == "demo_tag_opt_m_musculus_domesticus"
    assert res_mm["optimized_name"] != res_mmd["optimized_name"]


def test_core_server_and_registry_start_cleanly_without_optional_codon_packages():
    """K1 regression: simulate stdlib-only / portable / Docker env without dnachisel/numpy/python_codon_tables."""
    import subprocess
    probe = r"""
import importlib.abc, sys, json, pathlib
BLOCKED = {"dnachisel", "python_codon_tables", "numpy"}
class _Blocker(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, path, target=None):
        if fullname.split(".")[0] in BLOCKED:
            raise ModuleNotFoundError(f"simulated missing package: {fullname}")
        return None
sys.meta_path.insert(0, _Blocker())
root = pathlib.Path(sys.argv[1])
sys.path.insert(0, str(root / "engine"))
sys.path.insert(0, str(root / "applications" / "web"))
import server
from localbench.native import codon, orf, registry
from localbench.native.base import ToolError
hosts_info = server.native_codon_hosts()
prep_code = run_code = None
try:
    codon.TOOL.prepare({}, {"sequence": "ATGGCTGCTTAA"})
except ToolError as e:
    prep_code = e.code
try:
    codon.TOOL.run({}, {"sequence": "ATGGCTGCTTAA"})
except ToolError as e:
    run_code = e.code
orf_res = orf.TOOL.run({"min_aa": 10}, {"sequence": ">x\nATG" + "GCT" * 12 + "TAA\n"})
print(json.dumps({
    "has_codon": "native.codon" in registry.ids(),
    "hosts_available": hosts_info["available"],
    "hosts_count": len(hosts_info["hosts"]),
    "reason_present": bool(hosts_info["unavailable_reason"]),
    "prep_code": prep_code,
    "run_code": run_code,
    "orf_ok": len(orf_res["orfs"]) >= 1,
}))
"""
    proc = subprocess.run([sys.executable, "-c", probe, str(ROOT)], capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr
    out = __import__("json").loads(proc.stdout)
    assert out["has_codon"] is True
    assert out["hosts_available"] is False
    assert out["hosts_count"] == 0
    assert out["reason_present"] is True
    assert out["prep_code"] == "unavailable"
    assert out["run_code"] == "unavailable"
    assert out["orf_ok"] is True
